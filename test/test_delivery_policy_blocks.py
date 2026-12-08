"""Owned HTTP fixtures: permanent policy holds preserve consent and prevent sends."""
import hashlib
import unittest
import uuid
from datetime import datetime, timezone

import falcon
from api import delivery_policy_blocks as blocks
from api.shared.marketing_consent import restore
import test_delivery_admission as fixtures


class TestDeliveryPolicyBlocks(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.DeliveryAdmissionSafety(); self.f.setUp()
        self.db, self.cid, self.email = self.f.db, self.f.cid, self.f.email
        self.addCleanup(self.f.doCleanups)
        self.addCleanup(self.f.tearDown)
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.db.execute('delete from delivery_policy_blocks where send_id=%s', self.f.send)
        self.db.execute('delete from native_feedback_events where sink_id=%s', self.f.sink)
        self.db.execute('delete from automation_step_runs where id=%s', self.f.send)

    def callback(self, message='550 permanent failure for one or more recipients (blocked)',
                 recipient=None, send_id=None, kind='soft'):
        doc = {'format':1, 'batch_id':uuid.uuid4().hex, 'accesskey':self.f.key,
               'events':[{'t':kind, 'c':send_id or self.f.send,
                          'e':recipient or self.email, 'm':message}], 'statevents':[]}
        return doc, self.f.simulate_post('/api/events/'+self.f.sink, json=doc)

    def rejection(self, message='550 permanent failure for one or more recipients (blocked)'):
        attempt=self.f.doc(); self.assertTrue(self.f.admit(attempt).json['allowed'])
        self.assertEqual(self.f.finish(attempt['attempt_id'],'rejected').status_code,200)
        doc,response=self.callback(message)
        self.assertEqual(response.status_code,200,response.text)
        return doc

    def test_permanent_policy_hold_preserves_consent_and_blocks_next_http_admission(self):
        before=self.db.single(f'select props from contacts."contacts_{self.cid}" where email=%s',self.email)
        doc=self.rejection()
        again=self.f.simulate_post('/api/events/'+self.f.sink,json=doc)
        self.assertEqual(again.status_code,200,again.text)
        self.assertEqual(self.db.single('select count(*) from delivery_policy_blocks where cid=%s and email=%s',self.cid,self.email),1)
        self.assertFalse(blocks.blocked(self.db,self.f.admin_cookie['cid'],self.email))
        self.assertEqual(self.f.admit().json['reason'],'recipient_server_policy')
        props=self.db.single(f'select props from contacts."contacts_{self.cid}" where email=%s',self.email)
        for flag in ('Unsubscribed','Complained','Bounced'):
            self.assertEqual(props.get(flag),before.get(flag))
        self.assertFalse(self.db.single('select true from unsublogs where cid=%s and email=%s and (unsubscribed or complained or bounced)',self.cid,self.email))
        detail=self.f.user_get('/api/contactdata/'+self.email)['marketing_status']
        self.assertTrue(detail['policy_blocked']);self.assertTrue(detail['delivery_blocked'])
        self.assertFalse(detail['unsubscribed']);self.assertIn('review required',detail['label'])

    def test_import_or_reconsent_cannot_clear_delivery_hold(self):
        self.rejection()
        feed=self.f.user_post('/api/lists/'+self.f.list+'/feed',json={'email':self.email,'resubscribe':True})
        self.assertFalse(feed['marketing_eligible']);self.assertEqual(feed['suppression_reason'],'recipient_server_policy')
        self.f.suppress('unsub')
        with self.assertRaises(falcon.HTTPConflict) as raised:
            restore(self.db,self.cid,self.email,{'operation_id':hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
                'consented_at':datetime.now(timezone.utc).isoformat(),'source':'Owned fixture','tags':[]})
        self.assertEqual(raised.exception.title,'Delivery suppression prevents reconsent')
        self.assertTrue(blocks.blocked(self.db,self.cid,self.email))

    def test_ordinary_soft_bounce_does_not_create_policy_hold(self):
        for message in ('451 4.7.1 temporarily blocked','552 5.2.2 mailbox full','550 message too large'):
            with self.subTest(message=message):
                self.rejection(message)
                self.assertFalse(blocks.blocked(self.db,self.cid,self.email))

    def test_forged_recipient_has_no_hold_and_receipt_is_retained(self):
        other='other-'+uuid.uuid4().hex+'@example.invalid'
        _,response=self.callback(recipient=other)
        self.assertNotEqual(response.json.get('status'),'applied',response.text)
        self.assertFalse(blocks.blocked(self.db,self.cid,other))

    def test_notification_identity_collision_is_not_contact_marketing(self):
        self.db.execute('''insert into automation_step_runs
            (id,cid,automation_id,enrolment_id,contact_id,node_id,node_type,data)
            values(%s,%s,'fixture','fixture',0,'notify','notify_email',%s)''',self.f.send,self.cid,
            {'delivery_provider':'edcom','recipient_email':self.email})
        self.rejection()
        self.assertFalse(blocks.blocked(self.db,self.cid,self.email))

    def test_policy_classifier_requires_permanent_and_policy_evidence(self):
        for message in ('550 permanent failure (blocked)','permanent failure for one or more recipients (blocked)',
                        '554 5.7.1 rejected by policy','5.7.1 Delivery not authorized'):
            self.assertTrue(blocks.permanent_policy_refusal(message),message)
        for message in ('451 temporarily blocked','550 5.1.1 No such user','550 message too large',
                        'Mailbox full','blocked','sent',''):
            self.assertFalse(blocks.permanent_policy_refusal(message),message)
