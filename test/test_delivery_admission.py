import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
import shortuuid
import test_base
from api.shared import contacts
from api.shared.marketing_consent import restore


class DeliveryAdmissionSafety(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.cid=self.user_cookie['cid']
        self.sink=shortuuid.uuid();self.key='fixture-'+shortuuid.uuid()
        self.send=shortuuid.uuid()
        self.email='gate-'+uuid.uuid4().hex+'@example.invalid'
        self.list=self.user_post('/api/lists',json={'name':'gate fixture','lists':[],'supplists':[]})['id']
        self.user_post('/api/lists/'+self.list+'/feed',json={'email':self.email})
        self.db.execute('insert into sinks(id,cid,data) values(%s,%s,%s)',
            self.sink,self.cid,{'name':'gate fixture','accesskey':self.key})
        self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',
            self.send,self.cid,{'name':'gate fixture','lists':[],'supplists':[]})

    def tearDown(self):
        self.db.execute('delete from delivery_admissions where sink_id=%s',self.sink)
        self.db.execute('delete from native_feedback_batches where sink_id=%s',self.sink)
        self.db.execute('delete from sinks where id=%s',self.sink)
        self.db.execute('delete from campaigns where id=%s',self.send)
        super().tearDown()

    def doc(self):
        return {'accesskey':self.key,'attempt_id':uuid.uuid4().hex,'send_id':self.send,
                'delivery_id':'fixture-delivery','recipient':self.email}

    def admit(self,doc=None):
        return self.simulate_post('/api/delivery-admissions/'+self.sink,json=doc or self.doc())

    def finish(self,attempt,outcome):
        return self.simulate_post('/api/delivery-admissions/'+self.sink+'/finish',
            json={'accesskey':self.key,'attempt_id':attempt,'outcome':outcome})

    def suppress(self,kind):
        contacts.update(self.db,self.cid,{'email':self.email,'cmd':kind,'campid':self.send})

    def test_active_control_gets_one_non_reusable_admission(self):
        doc=self.doc();first=self.admit(doc)
        self.assertEqual(first.status_code,200);self.assertTrue(first.json['allowed'])
        self.assertEqual(first.json['valid_for_ms'],2000)
        again=self.admit(doc)
        self.assertFalse(again.json['allowed'])
        self.assertEqual(self.db.single('select count(*) from delivery_admissions where sink_id=%s',self.sink),1)


    def test_case_variant_legacy_profile_cannot_bypass_suppression(self):
        # Retained logs need not exist for a historical contact-only block.
        # Keep case-insensitive matching when optimising the final lookup.
        original=self.db.single('select props from contacts."contacts_'+self.cid+'" where email=%s',self.email)
        try:
            self.db.execute('update contacts."contacts_'+self.cid+'" set email=%s,props=props||%s::jsonb where email=%s',
                self.email.upper(), '{"Complained":["true"]}', self.email)
            response=self.admit()
            self.assertEqual(response.status_code,200)
            self.assertFalse(response.json['allowed'])
            self.assertEqual(response.json['reason'],'complained')
        finally:
            self.db.execute('update contacts."contacts_'+self.cid+'" set email=%s,props=%s where email=%s',
                self.email,original,self.email.upper())


    def test_case_fold_collision_preserves_any_profile_block(self):
        # Historical case variants must not make the result depend on row order.
        variant=self.email.upper()
        try:
            self.db.execute('insert into contacts."contacts_'+self.cid+'" (email,added,props) values(%s,0,%s)',
                variant,{'Email':[variant],'Complained':['true']})
            response=self.admit()
            self.assertEqual(response.status_code,200)
            self.assertFalse(response.json['allowed'])
            self.assertEqual(response.json['reason'],'complained')
        finally:
            self.db.execute('delete from contacts."contacts_'+self.cid+'" where email=%s',variant)

    def test_each_negative_state_blocks_new_handoff(self):
        for kind in ('unsub','complaint','bounce'):
            self.suppress(kind)
            response=self.admit()
            self.assertEqual(response.status_code,200)
            self.assertFalse(response.json['allowed'])
        self.assertEqual(self.db.single("select count(*) from delivery_admissions where sink_id=%s and status='blocked'",self.sink),3)

    def test_new_attempt_after_withdrawal_is_blocked_even_with_old_snapshot(self):
        original=self.doc();self.assertTrue(self.admit(original).json['allowed'])
        self.suppress('unsub')
        self.assertFalse(self.admit().json['allowed'])
        old_status=self.db.single('select status from delivery_admissions where sink_id=%s and attempt_id=%s',self.sink,original['attempt_id'])
        self.assertEqual(old_status,'admitted')  # Earlier in-flight cutoff is explicit.
        self.assertTrue(self.finish(original['attempt_id'],'sent').json['recorded'])
        self.assertFalse(self.admit().json['allowed'])

    def test_known_rejection_allows_new_attempt_but_unknown_does_not(self):
        first=self.doc();self.admit(first)
        self.assertEqual(self.finish(first['attempt_id'],'rejected').status_code,200)
        second=self.doc();self.assertTrue(self.admit(second).json['allowed'])
        self.assertEqual(self.finish(second['attempt_id'],'unknown').status_code,200)
        self.assertFalse(self.admit().json['allowed'])

    def test_sent_is_not_automatically_replayed(self):
        first=self.doc();self.admit(first);self.finish(first['attempt_id'],'sent')
        self.assertEqual(self.admit().json['reason'],'already_sent')

    def test_finish_is_idempotent_but_conflicting_result_is_refused(self):
        first=self.doc();self.admit(first)
        self.assertEqual(self.finish(first['attempt_id'],'sent').status_code,200)
        self.assertEqual(self.finish(first['attempt_id'],'sent').status_code,200)
        self.assertEqual(self.finish(first['attempt_id'],'rejected').status_code,409)

    def test_wrong_key_and_cross_owner_cannot_admit(self):
        doc=self.doc();doc['accesskey']='invalid'
        self.assertEqual(self.admit(doc).status_code,401)
        self.db.execute('update campaigns set cid=%s where id=%s','other-owner',self.send)
        self.assertEqual(self.admit().status_code,403)
        self.assertEqual(self.db.single('select count(*) from delivery_admissions where sink_id=%s',self.sink),0)

    def test_attempt_id_cannot_change_recipient_or_send(self):
        doc=self.doc();self.admit(doc)
        doc['recipient']='other@example.invalid'
        self.assertEqual(self.admit(doc).status_code,409)

    def test_concurrent_dispatchers_cannot_both_admit_same_delivery(self):
        barrier=Barrier(3)
        docs=[self.doc(),self.doc()]
        def request(doc):
            barrier.wait(timeout=10)
            return self.admit(doc)
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(request,doc) for doc in docs]
            barrier.wait(timeout=10)
            results=[job.result(timeout=20) for job in jobs]
        self.assertEqual([r.status_code for r in results],[200,200])
        self.assertEqual(sum(r.json['allowed'] for r in results),1)

    def test_explicit_consent_restores_only_opt_out_not_complaints(self):
        self.suppress('unsub')
        now=datetime.now(timezone.utc)
        self.db.execute('update marketing_consent_states set withdrawal_barrier_at=%s where cid=%s and email=%s',
                        now-timedelta(minutes=2),self.cid,self.email)
        evidence={'operation_id':uuid.uuid4().hex+uuid.uuid4().hex,
            'consented_at':(now-timedelta(minutes=1)).isoformat(),'source':'owned fixture','tags':[]}
        result=restore(self.db,self.cid,self.email,evidence)
        self.assertIn(result['status'],('restored','already_recorded'))
        self.assertTrue(self.admit().json['allowed'])
        self.suppress('complaint')
        from falcon import HTTPConflict
        with self.assertRaises(HTTPConflict):
            restore(self.db,self.cid,self.email,dict(evidence,operation_id=uuid.uuid4().hex+uuid.uuid4().hex))
