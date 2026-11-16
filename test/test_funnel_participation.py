import test_base
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from falcon import testing
from api.app import application
import uuid
import base64
from io import BytesIO
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from api import funnels
from api.shared.utils import MPDictReader
import shortuuid
from api import funnel_participation as lifecycle
from api.shared import contacts


class FunnelParticipationTests(test_base.TestBase):
    """Real database/API transitions, fake native delivery; no external network."""
    def setUp(self):
        super().setUp();self.cid=self.user_cookie['cid'];self.db.set_cid(self.cid)
        self.email='funnel-'+uuid.uuid4().hex+'@example.invalid';self.fid=shortuuid.uuid();self.other=shortuuid.uuid()
        self.mids=[shortuuid.uuid(),shortuuid.uuid()];self.om=shortuuid.uuid();self.sink=shortuuid.uuid();self.key=uuid.uuid4().hex
        self.lid=self.user_post('/api/lists',json={'name':'owned cancellation fixture'})['id']
        self.db.execute('insert into sinks(id,cid,data) values(%s,%s,%s)',self.sink,self.cid,{'name':'Fake native delivery','accesskey':self.key})
        for fid,tag,mids in ((self.fid,'family_first',self.mids),(self.other,'other_subscription',[self.om])):
            messages=[{'id':m,'whentype':'mins','whennum':10,'whentime':'','fromemail':'sender@example.invalid','fromname':'Fixture','returnpath':'sender@example.invalid','replyto':''} for m in mids]
            self.db.execute('insert into funnels(id,cid,data) values(%s,%s,%s)',fid,self.cid,{'name':'Owned fixture','type':'tags','active':True,'multiple':True,'tags':[tag],'exittags':[],'messages':messages,'count':0})
            for i,mid in enumerate(mids):
                self.db.execute('insert into messages(id,cid,data) values(%s,%s,%s)',mid,self.cid,{'funnel':fid,'who':'all','days':None,'dayoffset':0,'sendaddtags':['family_first_nurture'] if fid==self.fid and i==1 else [],'sendremtags':['family_first'] if fid==self.fid and i==1 else []})
        self.feed(tags=['family_first','other_subscription','ff_unengaged'])

    def tearDown(self):
        for table in ('funnel_dispatches','funnel_participations','funnelqueue'):
            self.db.execute('delete from '+table+' where cid=%s and email=%s',self.cid,self.email)
        self.db.execute('delete from delivery_admissions where sink_id=%s',self.sink)
        self.db.execute('delete from sinks where id=%s',self.sink)
        self.db.execute('delete from messages where cid=%s and id=any(%s)',self.cid,self.mids+[self.om])
        self.db.execute('delete from funnels where cid=%s and id=any(%s)',self.cid,[self.fid,self.other])
        super().tearDown()

    def feed(self,**kwargs):
        return self.user_post('/api/lists/'+self.lid+'/feed',json={'email':self.email,**kwargs})
    def tags(self):
        return set(x[0] for x in self.db.execute(f'''select v.value from contacts."contact_values_{self.cid}" v join contacts."contacts_{self.cid}" c using(contact_id) where c.email=%s and v.type='tag' ''',self.email))
    def pending(self,mid):
        return self.db.single('select count(*) from funnelqueue where cid=%s and email=%s and messageid=%s and not cancelled',self.cid,self.email,mid)
    def batch(self,mid=None):
        batch,accepted=lifecycle.register_batch(self.cid,mid or self.mids[0],[self.email]);self.assertEqual(accepted,[self.email]);self.db.execute('update funnelqueue set sent=true where id in (select queue_id from funnel_dispatches where batch_id=%s)',batch);return batch
    def admit(self,batch,mid=None):
        doc={'accesskey':self.key,'attempt_id':uuid.uuid4().hex,'send_id':mid or self.mids[0],'delivery_id':batch,'recipient':self.email}
        r=self.simulate_post('/api/delivery-admissions/'+self.sink,json=doc);self.assertEqual(r.status_code,200,r.text);return doc,r.json
    def sent(self,doc):
        r=self.simulate_post('/api/delivery-admissions/'+self.sink+'/finish',json={'accesskey':self.key,'attempt_id':doc['attempt_id'],'outcome':'sent'});self.assertEqual(r.status_code,200,r.text)

    def test_cancel_during_delay_only_cancels_its_funnel(self):
        self.assertEqual(self.pending(self.mids[0]),1);self.feed(removetags=['family_first','family_first_nurture'])
        self.assertEqual(self.pending(self.mids[0]),0);self.assertEqual(self.pending(self.om),1)
        self.assertNotIn('family_first_nurture',self.tags());self.assertEqual(self.tags(),{'other_subscription','ff_unengaged'})
        self.assertEqual(lifecycle.participation(self.db,self.cid,self.fid,self.email)[2],'cancelled')
        self.assertFalse(self.db.single('select 1 from unsublogs where cid=%s and email=%s',self.cid,self.email))

    def test_cancel_after_native_queue_preparation_blocks_handoff_and_callbacks(self):
        batch=self.batch();self.feed(removetags=['family_first']);_,result=self.admit(batch)
        self.assertFalse(result['allowed']);self.assertEqual(result['reason'],'funnel_cancelled')
        contacts.add_send(self.db,self.mids[0],[self.email]);contacts.add_send(self.db,self.mids[1],[self.email])
        self.assertEqual(self.pending(self.mids[1]),0);self.assertNotIn('family_first_nurture',self.tags())

    def test_already_admitted_race_does_not_run_completion_after_cancellation(self):
        first=self.batch();doc,result=self.admit(first);self.assertTrue(result['allowed'])
        self.feed(removetags=['family_first']);self.sent(doc)
        self.assertEqual(self.pending(self.mids[1]),0);self.assertNotIn('family_first_nurture',self.tags())
        self.assertTrue(self.db.single('select processed from funnel_dispatches where batch_id=%s and email=%s',first,self.email))

    def test_contact_deletion_blocks_pending_delivery_even_after_same_address_recreated(self):
        old=self.batch();old_id=self.db.single(f'select contact_id from contacts."contacts_{self.cid}" where email=%s',self.email)
        contacts.erase(self.db,self.cid,[self.email]);_,result=self.admit(old);self.assertFalse(result['allowed'])
        self.feed(tags=['family_first']);new_id=self.db.single(f'select contact_id from contacts."contacts_{self.cid}" where email=%s',self.email)
        self.assertNotEqual(old_id,new_id);_,result=self.admit(old);self.assertFalse(result['allowed'])
        fresh=self.batch();self.assertNotEqual(fresh,old);_,result=self.admit(fresh);self.assertTrue(result['allowed'])

    def test_explicit_reenrolment_starts_once_and_never_revives_old_batches(self):
        old=self.batch();old_doc,old_result=self.admit(old);self.assertTrue(old_result['allowed']);old_run=lifecycle.participation(self.db,self.cid,self.fid,self.email)[0]
        self.feed(removetags=['family_first']);self.feed(tags=['family_first']);self.feed(tags=['family_first'])
        new_run=lifecycle.participation(self.db,self.cid,self.fid,self.email)[0];self.assertNotEqual(old_run,new_run)
        self.assertEqual(self.pending(self.mids[0]),1);self.assertFalse(self.admit(old)[1]['allowed'])
        self.sent(old_doc);self.assertEqual(self.pending(self.mids[1]),0)
        for _ in range(2):
            contacts.update_tags(self.db,self.cid,[self.email],[],[],funnel=self.fid)
        self.assertEqual(self.pending(self.mids[0]),1)
        contacts.add_send(self.db,self.mids[0],[self.email]);self.assertEqual(self.pending(self.mids[1]),0)
        fresh=self.batch();doc,result=self.admit(fresh);self.assertTrue(result['allowed']);self.sent(doc);self.sent(doc)
        self.assertEqual(self.pending(self.mids[1]),1)
        contacts.add_send(self.db,self.mids[0],[self.email]);self.assertEqual(self.pending(self.mids[1]),1)

    def test_normal_completion_and_second_fresh_run(self):
        doc,result=self.admit(self.batch());self.assertTrue(result['allowed']);self.sent(doc)
        self.assertEqual(self.pending(self.mids[1]),1)
        doc,result=self.admit(self.batch(self.mids[1]),self.mids[1]);self.assertTrue(result['allowed']);self.sent(doc)
        self.assertIn('family_first_nurture',self.tags());self.assertNotIn('family_first',self.tags())
        self.assertEqual(lifecycle.participation(self.db,self.cid,self.fid,self.email)[2],'completed')
        self.feed(removetags=['family_first_nurture']);self.feed(tags=['family_first'])
        self.assertEqual(self.pending(self.mids[0]),2) # Historical completed + one new generation.
        self.assertEqual(self.db.single('select count(*) from funnelqueue where cid=%s and email=%s and messageid=%s and not sent and not cancelled',self.cid,self.email,self.mids[0]),1) # One fresh queue item; historical sends stay retired.


    def test_unknown_historical_native_batch_cannot_attach_to_a_reenrolled_run(self):
        self.db.execute('delete from funnel_participations where cid=%s and funnel_id=%s and email=%s',self.cid,self.fid,self.email)
        self.db.execute('update funnelqueue set run_id=null where cid=%s and email=%s and messageid=any(%s)',self.cid,self.email,self.mids)
        self.assertTrue(self.admit('legacy-batch')[1]['allowed'])
        self.feed(removetags=['family_first']);self.feed(tags=['family_first'])
        self.assertFalse(self.admit('legacy-batch')[1]['allowed'])
        self.assertEqual(self.pending(self.mids[0]),1)

    def test_bulk_entry_tag_removal_uses_the_same_cancellation(self):
        batch=self.batch();contacts.remove_tag_all_bucket.run(self.cid,0,1,'family_first')
        self.assertFalse(self.admit(batch)[1]['allowed']);self.assertNotIn('family_first_nurture',self.tags())
        self.assertEqual(self.pending(self.om),1)

    def test_list_removal_only_deletes_and_cancels_an_orphaned_contact(self):
        second=self.user_post('/api/lists',json={'name':'other list'})['id']
        self.user_post('/api/lists/'+second+'/feed',json={'email':self.email})
        batch=self.batch();contacts.remove_list_contacts(self.db,self.cid,self.lid,[self.email])
        self.assertTrue(self.admit(batch)[1]['allowed'])
        contacts.remove_list_contacts(self.db,self.cid,second,[self.email])
        self.assertFalse(self.admit(batch)[1]['allowed'])

    def test_cancellation_rolls_back_with_the_tag_change(self):
        before=lifecycle.participation(self.db,self.cid,self.fid,self.email)
        try:
            with self.db.transaction():
                contacts.update_tags(self.db,self.cid,[self.email],['-family_first'],[])
                raise RuntimeError('owned fixture rollback')
        except RuntimeError:pass
        self.assertEqual(lifecycle.participation(self.db,self.cid,self.fid,self.email),before)
        self.assertIn('family_first',self.tags());self.assertEqual(self.pending(self.mids[0]),1)


    def run_worker(self,transport,provider="fixture-native"):
        route=self.db.single('select data from companies where id=%s',self.cid)['routes'][0]
        self.db.execute('update funnels set data=data||%s where id=%s',{'route':route},self.fid)
        for mid in self.mids:self.db.execute('update messages set data=data||%s where id=%s',{'supptags':[],'suppsegs':[],'supplists':[],'subject':'Owned fake delivery'},mid)
        self.db.execute("update funnelqueue set ts=now()-interval '1 minute' where cid=%s and email=%s and messageid=%s",self.cid,self.email,self.mids[0])
        sink={'id':self.sink,'cid':self.cid,'url':'http://fake.invalid','accesskey':self.key,'failed_update':False}
        with patch.object(funnels,'choose_backend',return_value=(sink,provider)),patch.object(funnels,'generate_html',return_value=('<p>Fake delivery only</p>',None)),patch.object(funnels.requests,'post',side_effect=transport) as mocked:
            funnels.send_message.run(self.cid,0,self.mids[0],'example.invalid',1,[{'id':self.lid}],datetime.utcnow().isoformat()+'Z',100)
            return mocked.call_count

    def test_actual_worker_encodes_a_run_bound_batch_and_fake_smtp_advances_once(self):
        admitted=[]
        def transport(url,**kwargs):
            self.assertTrue(url.endswith('/send-lists'));doc=kwargs['json']
            rows=list(MPDictReader(BytesIO(base64.b64decode(doc['listdata']))));self.assertEqual([r['Email'] for r in rows],[self.email])
            receipt,result=self.admit(doc['sendid']);self.assertTrue(result['allowed']);admitted.append(receipt)
            return SimpleNamespace(raise_for_status=lambda:None)
        self.assertEqual(self.run_worker(transport),1)
        self.assertEqual(self.pending(self.mids[1]),0)
        self.sent(admitted[0]);self.sent(admitted[0]);self.assertEqual(self.pending(self.mids[1]),1)

    def test_actual_worker_does_not_submit_a_cancelled_delay(self):
        self.feed(removetags=['family_first']);self.assertEqual(self.run_worker(lambda *a,**k:self.fail('Unexpected provider call')),0)

    def test_actual_worker_rechecks_cancellation_after_audience_preparation(self):
        denied=[]
        def transport(url,**kwargs):
            self.feed(removetags=['family_first']);_,result=self.admit(kwargs['json']['sendid'])
            self.assertFalse(result['allowed']);denied.append(result['reason'])
            return SimpleNamespace(raise_for_status=lambda:None)
        self.assertEqual(self.run_worker(transport),1);self.assertEqual(denied,['funnel_cancelled'])
        self.assertEqual(self.pending(self.mids[1]),0);self.assertNotIn('family_first_nurture',self.tags())

    def test_ambiguous_provider_submission_is_not_automatically_replayed(self):
        seen=[]
        def uncertain(url,**kwargs):
            seen.append(kwargs['json']['sendid']);raise TimeoutError('Owned ambiguous fake handoff')
        self.assertEqual(self.run_worker(uncertain),1)
        self.assertEqual(self.run_worker(lambda *a,**k:self.fail('Ambiguous handoff replayed')),0)
        self.feed(removetags=['family_first']);self.feed(tags=['family_first'])
        self.assertFalse(self.admit(seen[0])[1]['allowed']);self.assertEqual(self.pending(self.mids[0]),1)


    def test_direct_provider_handoffs_advance_the_current_run_once(self):
        for provider in ('mailgun','ses','sparkpost','easylink','smtprelay'):
            with self.subTest(provider=provider):
                self.feed(removetags=['family_first','family_first_nurture']);self.feed(tags=['family_first'])
                with patch.object(funnels,provider+'_send',return_value=None) as fake,patch.object(funnels,'client_domain',return_value='example.invalid'):
                    self.assertEqual(self.run_worker(lambda *a,**k:self.fail('Unexpected native request'),provider=provider),0)
                    self.assertEqual(fake.call_count,1);self.assertTrue(fake.call_args.kwargs['raise_err'])
                self.assertEqual(self.pending(self.mids[1]),1)

    def test_direct_provider_cancellation_after_preparation_is_checked_before_api_handoff(self):
        original=lifecycle.register_batch
        def reserve_then_cancel(*args):
            result=original(*args);self.feed(removetags=['family_first']);return result
        with patch.object(lifecycle,'register_batch',side_effect=reserve_then_cancel),patch.object(funnels,'mailgun_send') as fake,patch.object(funnels,'client_domain',return_value='example.invalid'):
            self.run_worker(lambda *a,**k:self.fail('Unexpected native request'),provider='mailgun')
            fake.assert_not_called()
        self.assertEqual(self.pending(self.mids[1]),0);self.assertNotIn('family_first_nurture',self.tags())

    def test_uncertain_direct_handoff_is_held_without_completion_or_automatic_retry(self):
        with patch.object(funnels,'mailgun_send',side_effect=TimeoutError('Owned ambiguous fake API')) as fake,patch.object(funnels,'client_domain',return_value='example.invalid'):
            self.run_worker(lambda *a,**k:self.fail('Unexpected native request'),provider='mailgun')
            self.run_worker(lambda *a,**k:self.fail('Unexpected native request'),provider='mailgun')
            self.assertEqual(fake.call_count,1)
        self.assertEqual(self.pending(self.mids[1]),0)


    def test_funnel_cancellation_does_not_block_a_broadcast_with_a_colliding_id(self):
        batch=self.batch();self.feed(removetags=['family_first'])
        self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',self.mids[0],self.cid,{'name':'Owned collision fixture'})
        try:
            self.assertFalse(self.admit(batch)[1]['allowed'])
            self.assertTrue(self.admit('independent-broadcast-batch')[1]['allowed'])
        finally:self.db.execute('delete from campaigns where id=%s',self.mids[0])


    def test_reenrolment_during_preparation_cannot_bind_the_old_worker_to_the_new_run(self):
        original=lifecycle.register_batch
        old_run=lifecycle.participation(self.db,self.cid,self.fid,self.email)[0]
        def cancel_reenrol_then_bind(*args):
            self.feed(removetags=['family_first']);self.feed(tags=['family_first'])
            return original(*args)
        with patch.object(lifecycle,'register_batch',side_effect=cancel_reenrol_then_bind):
            self.assertEqual(self.run_worker(lambda *a,**k:self.fail('Stale worker revived the fresh run')),0)
        current=lifecycle.participation(self.db,self.cid,self.fid,self.email)
        self.assertNotEqual(current[0],old_run)
        self.assertEqual(self.db.single('select count(*) from funnelqueue where cid=%s and email=%s and run_id=%s and not sent and not cancelled',self.cid,self.email,current[0]),1)
        self.assertFalse(self.db.single('select 1 from funnel_dispatches where cid=%s and email=%s and run_id=%s',self.cid,self.email,current[0]))


    def test_concurrent_cancellation_and_admission_have_one_safe_boundary(self):
        batch=self.batch();barrier=Barrier(2)
        doc={'accesskey':self.key,'attempt_id':uuid.uuid4().hex,'send_id':self.mids[0],'delivery_id':batch,'recipient':self.email}
        def permission():
            client=testing.TestClient(application);barrier.wait(timeout=5)
            return client.simulate_post('/api/delivery-admissions/'+self.sink,json=doc)
        def remove():
            client=testing.TestClient(application);barrier.wait(timeout=5)
            return client.simulate_post('/api/lists/'+self.lid+'/feed',json={'email':self.email,'removetags':['family_first','family_first_nurture']},headers={'X-Auth-UID':self.user_cookie['uid'],'X-Auth-Cookie':self.user_cookie['id']})
        with ThreadPoolExecutor(2) as pool:
            one=pool.submit(permission);two=pool.submit(remove)
            admission=one.result(timeout=10);removal=two.result(timeout=10)
        self.assertEqual(admission.status_code,200,admission.text);self.assertEqual(removal.status_code,200,removal.text)
        if admission.json['allowed']:self.sent(doc) # Already admitted is the documented race.
        self.assertFalse(self.admit(batch)[1]['allowed']);self.assertEqual(self.pending(self.mids[1]),0)
        self.assertNotIn('family_first_nurture',self.tags());self.assertEqual(self.pending(self.om),1)


    def test_legacy_in_progress_completion_stays_completion_not_cancellation(self):
        self.db.execute('delete from funnel_participations where cid=%s and funnel_id=%s and email=%s',self.cid,self.fid,self.email)
        self.db.execute('update funnelqueue set run_id=null where cid=%s and email=%s and messageid=any(%s)',self.cid,self.email,self.mids)
        contacts.add_send(self.db,self.mids[0],[self.email])
        contacts.add_send(self.db,self.mids[1],[self.email])
        self.assertEqual(lifecycle.participation(self.db,self.cid,self.fid,self.email)[2],'completed')
        self.assertIn('family_first_nurture',self.tags());self.assertNotIn('family_first',self.tags())
        self.feed(removetags=['family_first_nurture']);self.feed(tags=['family_first'])
        contacts.add_send(self.db,self.mids[1],[self.email])
        self.assertNotIn('family_first_nurture',self.tags());self.assertIn('family_first',self.tags())
