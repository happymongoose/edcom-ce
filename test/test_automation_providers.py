import json,os,tempfile,unittest,threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit,parse_qs
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from cryptography.fernet import Fernet
import shortuuid
import test_automation_execution as fixtures
from api import automations as a,automation_providers as p,customer_connections as c,provider_transport as t

class TestAutomationProviders(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.TestAutomationExecution();self.f.setUp();self.db=self.f.db;self.cid=self.f.user_cookie['cid'];self.db.set_cid(self.cid)
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        key=Path(self.temp.name)/'key';key.write_bytes(Fernet.generate_key());key.chmod(0o600)
        self.env=patch.dict(os.environ,{'CUSTOMER_CONNECTIONS_KEY_FILE':str(key),'webroot':'https://edcom.example.com'});self.env.start();self.addCleanup(self.env.stop)
        self.ids={};self.collisions=[]
        for provider in c.PROVIDERS:
            doc={**c.DEFAULTS[provider],'revision':0,**({'username':'owned-key','password':'owned-smtp-secret'} if provider=='postmark' else {'token':'owned-ntfy-secret','default_topic':'owned-topic'})}
            result=self.f.simulate_put('/api/customer-connections/'+provider,json=doc,headers={**self.f.headers(),c.ACTION_HEADER:'1'})
            self.assertEqual(result.status_code,200,result.text);self.ids[provider]=result.json['id']
    def tearDown(self):
        for ident in self.collisions:
            for table in ('campaigns','messages'):self.db.execute('delete from '+table+' where id=%s and cid=%s',ident,self.cid)
        self.db.execute("delete from hourstats where cid=%s and sinkid='postmark'",self.cid)
        self.db.execute('delete from customer_connections where owner_cid=%s',self.cid)
        self.db.execute('delete from customer_connection_audit where owner_cid=%s',self.cid)
        self.f.tearDown()
        self.f.doCleanups()
    def publish(self,aid):
        review=self.f.user_get('/api/automations/'+aid+'/publish-impact')['review']
        result=self.f.simulate_post('/api/automations/'+aid+'/publish',json={'request_id':'owned-provider-'+shortuuid.uuid(),'review':review,'resolutions':{},'accept_exit_rules':True},headers=self.f.headers())
        self.assertEqual(result.status_code,200,result.text);return result.json
    def workflow(self,provider='ntfy',body=None):
        if provider=='postmark':
            source=self.f.create_send_email_automation();node=source['draft']['nodes'][0]
            self.f.addCleanup(self.f.cleanup,source['id'])
            node.update(type='send_postmark',delivery_service='postmark',provider_connection_id=self.ids['postmark'])
            self.f.user_patch('/api/automations/'+source['id'],json={'draft':{'nodes':[node]}})
            if body is not None:
                response=self.f.simulate_patch('/api/automations/'+source['id']+'/emails/'+source['execution_email_id'],json={'rawText':body,'preheader':'Owned preheader'},headers=self.f.headers())
                self.assertEqual(response.status_code,200,response.text)
            return self.publish(source['id'])
        source=self.f.create_automation(nodes=[{'id':'notify','type':'send_ntfy','label':'Owned notification','provider_connection_id':self.ids['ntfy'],'topic':'','title':'Hello {{First Name}}','message':'Contact {{Email}}','priority':3,'click_url':'https://example.com/login'}])
        self.f.addCleanup(self.f.cleanup,source['id'])
        return source
    def enrol(self,source):
        email,_=self.f.create_contact();return email,self.f.enrol(source['id'],email)
    def test_existing_contact_continues_after_republication(self):
        for provider in ('ntfy','postmark'):
            with self.subTest(provider=provider):
                source=self.workflow(provider);email,enrol=self.enrol(source)
                published=self.publish(source['id'])
                self.assertGreater(published['published_revision'],enrol['published_revision'])
                transport='ntfy_publish' if provider=='ntfy' else 'postmark_submit'
                with patch('api.provider_transport.'+transport,return_value={'accepted':True}) as send:
                    result=self.f.run_next(source['id'],enrol['id'])
                self.assertEqual(result.status_code,200,result.text);send.assert_called_once()
                self.assertEqual(result.json['enrolment']['status'],'completed')
                self.assertEqual(result.json['step_run']['published_revision'],published['published_revision'])
    def test_removed_node_resolution_continues_at_new_provider_node(self):
        source=self.workflow('postmark');email,enrol=self.enrol(source)
        node=dict(source['published']['nodes'][0]);old_id=node['id'];node['id']='replacement'
        self.f.user_patch('/api/automations/'+source['id'],json={'draft':{'nodes':[node]}})
        review=self.f.user_get('/api/automations/'+source['id']+'/publish-impact')['review']
        published=self.f.simulate_post('/api/automations/'+source['id']+'/publish',json={
            'request_id':'owned-provider-move-'+shortuuid.uuid(),'review':review,
            'resolutions':{old_id:{'action':'move','destination_node_id':'replacement'}}},headers=self.f.headers())
        self.assertEqual(published.status_code,200,published.text)
        self.assertEqual(self.f.enrolment_data(enrol['id'])['current_node_id'],'replacement')
        with patch('api.provider_transport.postmark_submit',return_value={'accepted':True}) as send:
            result=self.f.run_next(source['id'],enrol['id'])
        self.assertEqual(result.status_code,200,result.text);send.assert_called_once()
        self.assertEqual(result.json['enrolment']['status'],'completed')
    def test_change_after_step_preparation_still_prevents_submission(self):
        source=self.workflow();email,enrol=self.enrol(source)
        original=p.execute
        def change(db,cid,aid,*args,**kwargs):
            db.execute("update automations set data=data||%s where cid=%s and id=%s",
                {'published_revision':source['published_revision']+1},cid,aid)
            return original(db,cid,aid,*args,**kwargs)
        with patch('api.automation_providers.execute',side_effect=change),patch('api.provider_transport.ntfy_publish') as send:
            result=self.f.run_next(source['id'],enrol['id'])
        self.assertEqual(result.status_code,400,result.text);send.assert_not_called()
        self.assertEqual(result.json['title'],'Automation changed before provider submission')
        self.assertEqual(self.f.enrolment_data(enrol['id'])['status'],'held')
    def test_policy_hold_stops_native_and_postmark_before_reservation_or_transport(self):
        for provider in ('edcom','postmark'):
            with self.subTest(provider=provider):
                if provider=='edcom':
                    source=self.f.create_send_email_automation();self.f.addCleanup(self.f.cleanup,source['id'])
                else:source=self.workflow('postmark')
                email,enrol=self.enrol(source)
                self.db.execute('''insert into delivery_policy_blocks(cid,email,reason,sink_id,send_id)
                    values(%s,%s,'recipient_server_policy','owned-fixture','owned-fixture')''',self.cid,email)
                try:
                    with patch('api.automations.send_backend_mail') as native,patch('api.provider_transport.postmark_submit') as postmark:
                        result=self.f.run_next(source['id'],enrol['id'])
                    self.assertEqual(result.status_code,400,result.text)
                    self.assertEqual(result.json['title'],'Delivery blocked by receiving server')
                    native.assert_not_called();postmark.assert_not_called()
                    self.assertEqual(self.f.enrolment_data(enrol['id'])['status'],'held')
                    run=self.f.step_runs(source['id'],enrol['id'])[0][-1]
                    self.assertNotIn('email_reserved_at',run)
                    self.assertNotIn('provider_attempt_state',run)
                finally:self.db.execute('delete from delivery_policy_blocks where cid=%s and email=%s',self.cid,email)
    def test_ntfy_real_executor_freezes_default_topic_personalizes_and_advances(self):
        source=self.workflow();self.assertEqual(source['published']['nodes'][0]['topic'],'owned-topic')
        email,enrol=self.enrol(source)
        with patch('api.provider_transport.ntfy_publish',return_value={'accepted':True,'provider_message_id':'owned-notification','device_receipt_confirmed':False}) as send:
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,200,result.text)
            args=send.call_args.args;self.assertEqual(args[1],'owned-ntfy-secret');self.assertEqual(args[2]['topic'],'owned-topic');self.assertEqual(args[2]['message'],'Contact '+email)
        self.assertEqual(result.json['enrolment']['status'],'completed');self.assertEqual(result.json['step_run']['provider_attempt_state'],'accepted')
        self.assertFalse(result.json['step_run']['device_receipt_confirmed']);self.assertNotIn('owned-ntfy-secret',result.text)
    def test_postmark_real_executor_builds_independently_parsed_mime_and_owned_counters(self):
        source=self.workflow('postmark','<p>Hello {{First Name}}</p><a href="https://example.com/login">Login</a>')
        email,enrol=self.enrol(source)
        with patch('api.provider_transport.postmark_submit',return_value={'accepted':True,'delivery_confirmed':False}) as send,patch('api.automations.send_backend_mail') as native:
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,200,result.text);native.assert_not_called()
            config,secret,wire,sender,recipient=send.call_args.args;message=BytesParser(policy=policy.default).parsebytes(wire)
            self.assertEqual(secret,'owned-smtp-secret');self.assertEqual(recipient,email);self.assertEqual(message['To'],email);self.assertEqual(message['X-PM-Message-Stream'],'outbound')
            self.assertIn('Owned preheader',message.get_body(preferencelist=('html',)).get_content());self.assertIn('https://edcom.example.com/l?',message.get_body(preferencelist=('html',)).get_content())
            self.assertFalse(message.defects);self.assertIn('pm-',message['Message-ID']);self.assertNotIn('owned-smtp-secret',wire.decode())
        self.assertTrue(result.json['step_run']['sent']);self.assertEqual(result.json['step_run']['email_delivery_status'],'accepted');self.assertFalse(result.json['step_run']['delivery_confirmed'])
        self.assertEqual(self.db.single("select sum(send) from hourstats where cid=%s and campid=%s and sinkid='postmark'",self.cid,result.json['step_run']['id']),1)
    def test_uncertain_notification_is_held_and_cannot_automatically_repeat(self):
        source=self.workflow();email,enrol=self.enrol(source)
        with patch('api.provider_transport.ntfy_publish',side_effect=t.TransportError('submission_uncertain',uncertain=True)) as send:
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,400,result.text)
            current=self.f.enrolment_data(enrol['id']);self.assertEqual(current['status'],'held')
            self.db.execute('update automation_enrolments set data=data||%s where cid=%s and id=%s',{'status':'ready'},self.cid,enrol['id'])
            second=self.f.run_next(source['id'],enrol['id']);self.assertEqual(second.status_code,400,second.text);self.assertEqual(send.call_count,1)
            self.assertEqual(self.f.enrolment_data(enrol['id'])['status'],'held')
    def test_definite_temporary_rejection_uses_bounded_existing_backoff(self):
        source=self.workflow();email,enrol=self.enrol(source)
        with patch('api.provider_transport.ntfy_publish',side_effect=t.TransportError('rate_limited',retryable=True)):
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,400,result.text)
        current=self.f.enrolment_data(enrol['id']);self.assertEqual(current['status'],'ready');self.assertEqual(current['retry_count'],1);self.assertTrue(current['retry_after'])
        self.assertEqual(self.f.step_runs(source['id'],enrol['id'])[0][-1]['provider_attempt_state'],'not_sent')
    def test_secret_rotation_works_but_destination_change_requires_republication(self):
        for change,expected in (({'token':'rotated-secret'},200),({'server_url':'https://other.example.com','token':'rotated-secret'},400)):
            source=self.workflow();email,enrol=self.enrol(source);row=c.current(self.db,self.cid,'ntfy')
            updated=self.f.simulate_put('/api/customer-connections/ntfy',json={**row[2],'revision':row[1],**change},headers={**self.f.headers(),c.ACTION_HEADER:'1'});self.assertEqual(updated.status_code,200,updated.text)
            with patch('api.provider_transport.ntfy_publish',return_value={'accepted':True}) as send:
                result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,expected,result.text)
                if expected==200:self.assertEqual(send.call_args.args[1],'rotated-secret')
                else:send.assert_not_called()
    def test_late_logged_in_exit_prevents_network_submission(self):
        source=self.workflow();self.f.user_patch('/api/automations/'+source['id'],json={'exit_rules':[{'type':'has_tag','tags':['logged_in']}]});source=self.publish(source['id']);email,enrol=self.enrol(source)
        original=p.execute
        def late(db,cid,aid,current,*args,**kwargs):
            db.execute('insert into contacts."contact_values_'+cid+'"(contact_id,type,value) values(%s,%s,%s)',current['contact_id'],'tag','logged_in')
            self.assertIsNotNone(a.exit_rules.matching_rule(db,cid,current['contact_id'],db.automations.get(aid)['published']))
            return original(db,cid,aid,current,*args,**kwargs)
        with patch('api.automation_providers.execute',side_effect=late),patch('api.provider_transport.ntfy_publish') as send:
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,200,result.text);send.assert_not_called()
        self.assertEqual(result.json['enrolment']['status'],'exited')
    def test_accepted_notification_survives_ack_failure_without_duplicate(self):
        source=self.workflow();email,enrol=self.enrol(source)
        with patch('api.provider_transport.ntfy_publish',return_value={'accepted':True}) as send:
            with patch('api.automations._advance_claimed_enrolment',side_effect=a.falcon.HTTPBadRequest(title='Owned acknowledgement failure')):
                first=self.f.run_next(source['id'],enrol['id']);self.assertEqual(first.status_code,400,first.text)
            self.db.execute('update automation_enrolments set data=data||%s where cid=%s and id=%s',{'status':'ready'},self.cid,enrol['id'])
            second=self.f.run_next(source['id'],enrol['id']);self.assertEqual(second.status_code,200,second.text);self.assertEqual(send.call_count,1)
        self.assertTrue(second.json['step_run']['provider_duplicate_avoided']);self.assertEqual(second.json['enrolment']['status'],'completed')
    def test_foreign_or_removed_connection_cannot_publish(self):
        source=self.f.create_automation();node={'id':'notify','type':'send_ntfy','label':'Owned','provider_connection_id':'foreign-id','topic':'owned','title':'Test','message':'Test'}
        self.f.user_patch('/api/automations/'+source['id'],json={'draft':{'nodes':[node]}})
        with patch('api.provider_transport.ntfy_publish') as send:
            review=self.f.simulate_get('/api/automations/'+source['id']+'/publish-impact',headers=self.f.headers());self.assertEqual(review.status_code,200,review.text)
            self.assertTrue(any(b['code']=='invalid_proposed_workflow' for b in review.json['blockers']))
            rejected=self.f.simulate_post('/api/automations/'+source['id']+'/publish',json={'request_id':'owned-foreign-'+shortuuid.uuid(),'review':review.json['review'],'resolutions':{}},headers=self.f.headers())
            self.assertEqual(rejected.status_code,400,rejected.text);send.assert_not_called()
    def test_postmark_clicks_preserve_owned_engagement_and_link_tags(self):
        source=self.workflow('postmark','<a href="https://example.com/login" data-edcom-add-tags=\'["postmark_clicked"]\'>Login</a>');email,enrol=self.enrol(source)
        with patch('api.provider_transport.postmark_submit',return_value={'accepted':True}) as send:
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,200,result.text)
            message=BytesParser(policy=policy.default).parsebytes(send.call_args.args[2])
        class Links(HTMLParser):
            urls=[]
            def handle_starttag(self,tag,attrs):
                if tag=='a':self.urls.append(dict(attrs).get('href'))
        parser=Links();parser.feed(message.get_body(preferencelist=('html',)).get_content());url=urlsplit(parser.urls[0]);params={k:v[0] for k,v in parse_qs(url.query).items()}
        click=self.f.simulate_get('/l',params=params);self.assertEqual(click.status_code,301,click.text)
        self.assertEqual(self.db.single("select count(*) from automation_email_events where send_step_run_id=%s and event_type='click'",result.json['step_run']['id']),1)
        self.assertTrue(self.db.single('select true from contacts."contact_values_'+self.cid+'" where contact_id=%s and type=%s and value=%s',enrol['contact_id'],'tag','postmark_clicked'))
        params['r']='pm-'+shortuuid.uuid();bad=self.f.simulate_get('/l',params=params);self.assertEqual(bad.status_code,400)

    def test_accepted_external_message_with_failed_database_transaction_is_not_replayed(self):
        source=self.workflow();email,enrol=self.enrol(source);original=a._patch_step_run
        def fail_receipt(db,cid,run_id,data):
            if data.get('provider_attempt_state')=='accepted':raise RuntimeError('owned post-submission rollback')
            return original(db,cid,run_id,data)
        with patch('api.provider_transport.ntfy_publish',return_value={'accepted':True}) as send:
            with patch('api.automations._patch_step_run',side_effect=fail_receipt):
                first=self.f.run_next(source['id'],enrol['id']);self.assertEqual(first.status_code,500,first.text)
            run=self.f.step_runs(source['id'],enrol['id'])[0][-1];self.assertEqual(run['provider_attempt_state'],'reserved')
            self.db.execute('update automation_enrolments set data=data||%s where cid=%s and id=%s',{'status':'ready','claim_token':None},self.cid,enrol['id'])
            second=self.f.run_next(source['id'],enrol['id']);self.assertEqual(second.status_code,400,second.text);self.assertEqual(send.call_count,1)
            self.assertEqual(self.f.enrolment_data(enrol['id'])['status'],'held')
    def test_competing_workers_can_submit_only_once(self):
        source=self.workflow();email,enrol=self.enrol(source);entered=threading.Event();release=threading.Event()
        def deliver(*args):entered.set();release.wait(5);return {'accepted':True}
        with patch('api.provider_transport.ntfy_publish',side_effect=deliver) as send,ThreadPoolExecutor(max_workers=2) as pool:
            first=pool.submit(self.f.run_next,source['id'],enrol['id']);self.assertTrue(entered.wait(5))
            second=pool.submit(self.f.run_next,source['id'],enrol['id']);release.set()
            results=[first.result(timeout=10),second.result(timeout=10)]
        self.assertEqual(send.call_count,1);self.assertEqual(sum(r.status_code==200 for r in results),1)
    def test_provider_acceptance_does_not_update_colliding_campaign_or_message(self):
        source=self.workflow('postmark');email,enrol=self.enrol(source)
        def accepted(*args):
            run=self.db.single('select id from automation_step_runs where cid=%s and enrolment_id=%s',self.cid,enrol['id']);self.collisions.append(run)
            for table in ('campaigns','messages'):self.db.execute('insert into '+table+'(id,cid,data) values(%s,%s,%s)',run,self.cid,{'send':17,'delivered':29,'soft':0})
            return {'accepted':True,'delivery_confirmed':False}
        with patch('api.provider_transport.postmark_submit',side_effect=accepted):
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,200,result.text)
        for table in ('campaigns','messages'):self.assertEqual(self.db.single('select data from '+table+' where id=%s',self.collisions[0]),{'send':17,'delivered':29,'soft':0})
    def test_template_contact_values_are_escaped_and_never_executed(self):
        rendered=p.personalize('<p>{{First Name}} / {{Email}}</p>',{'First Name':'<img src=x onerror=alert(1)>','Email':'owned@example.com'},escaped=True)
        self.assertIn('&lt;img',rendered);self.assertNotIn('<img',rendered)
        canary="{{ self.__class__ }} {% import 'os' as os %}"
        self.assertIn('{% import',p.personalize(canary,{}));self.assertNotIn('posix',p.personalize(canary,{}))
    def test_repeated_contact_tokens_stop_before_output_allocation_exceeds_bound(self):
        with self.assertRaises(a.falcon.HTTPBadRequest):p.personalize('{{Name}}'*1000,{'Name':'x'*65536},escaped=True,limit=1048576)
    def test_rollback_safe_representation_cannot_fall_back_to_native_on_an_old_runtime(self):
        source=self.workflow('postmark');self.assertEqual(source['published']['nodes'][0]['type'],'send_postmark')
        unsafe={**source['draft']['nodes'][0],'type':'send_email','delivery_service':'postmark'}
        result=self.f.simulate_patch('/api/automations/'+source['id'],json={'draft':{'nodes':[unsafe]}},headers=self.f.headers())
        self.assertEqual(result.status_code,400,result.text)
    def test_postmark_uses_approved_from_without_native_return_path_or_postal_route(self):
        source=self.f.create_send_email_automation_with_options(returnpath='',fromemail='sender@example.com')
        node=source['draft']['nodes'][0];node.update(type='send_postmark',delivery_service='postmark',provider_connection_id=self.ids['postmark'])
        self.f.user_patch('/api/automations/'+source['id'],json={'draft':{'nodes':[node]}});source=self.publish(source['id']);email,enrol=self.enrol(source)
        with patch('api.provider_transport.postmark_submit',return_value={'accepted':True}) as send,patch('api.automations._automation_execution_route') as native_route:
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,200,result.text);native_route.assert_not_called();self.assertEqual(send.call_args.args[3],'sender@example.com')
    def test_postmark_uses_reserved_ab_subject_and_records_one_accepted_sample(self):
        source=self.workflow('postmark');aid=source['id'];eid=source['published']['nodes'][0]['automation_email_id']
        started=self.f.simulate_post('/api/automations/'+aid+'/emails/'+eid+'/subject-tests',json={'action':'start','previous_id':None,'maximum_sends':2,'hours':24,'metric':'ctr','variants':[{'subject':'Owned variant A','weight':50},{'subject':'Owned variant B','weight':50}]},headers=self.f.headers())
        self.assertEqual(started.status_code,200,started.text);email,enrol=self.enrol(source)
        with patch('api.provider_transport.postmark_submit',return_value={'accepted':True}) as send:
            result=self.f.run_next(aid,enrol['id']);self.assertEqual(result.status_code,200,result.text)
            message=BytesParser(policy=policy.default).parsebytes(send.call_args.args[2]);self.assertIn(str(message['Subject']),('Owned variant A','Owned variant B'));self.assertEqual(str(message['Subject']),result.json['step_run']['subject'])
        samples=self.db.execute('select data from automation_subject_sends where cid=%s and automation_id=%s',self.cid,aid).fetchall();self.assertEqual(len(samples),1);self.assertEqual(samples[0][0]['status'],'accepted')
    def test_elapsed_wait_allows_a_new_notification_visit_without_reusing_receipt(self):
        from datetime import datetime,timedelta
        nodes=[{'id':'notify','type':'send_ntfy','label':'Owned notification','provider_connection_id':self.ids['ntfy'],'topic':'owned-topic','title':'Owned','message':'Owned','priority':3},{'id':'wait','type':'wait_duration','label':'Wait','duration':{'days':0,'hours':0,'minutes':5}},{'id':'go','type':'go_to','label':'Repeat','target_node_id':'notify'}]
        source=self.f.create_automation(nodes=nodes);email,enrol=self.enrol(source)
        with patch('api.provider_transport.ntfy_publish',return_value={'accepted':True}) as send:
            first=self.f.run_next(source['id'],enrol['id']);self.assertEqual(first.status_code,200,first.text)
            waiting=self.f.run_next(source['id'],enrol['id']);self.assertEqual(waiting.json['enrolment']['status'],'waiting');state=waiting.json['enrolment'];past=(datetime.utcnow()-timedelta(minutes=6)).isoformat()+'Z';state['wait']['started_at']=past;state['wake_at']=past
            self.db.execute('update automation_enrolments set data=data||%s where id=%s',state,enrol['id'])
            for _ in range(3):
                result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(send.call_count,2);self.assertEqual(result.json['step_run']['provider_attempt_state'],'accepted')
    def test_late_pause_uses_canonical_status_and_prevents_both_provider_handoffs(self):
        for provider in ('ntfy','postmark'):
            source=self.workflow(provider);email,enrol=self.enrol(source);original=p.execute
            def pause_before_submission(db,cid,aid,current,*args,**kwargs):
                paused=self.f.simulate_post('/api/automations/'+aid+'/pause',headers=self.f.headers())
                self.assertEqual(paused.status_code,200,paused.text);self.assertEqual(paused.json['status'],'paused')
                return original(db,cid,aid,current,*args,**kwargs)
            with patch('api.automation_providers.execute',side_effect=pause_before_submission),patch('api.provider_transport.ntfy_publish') as notify,patch('api.provider_transport.postmark_submit') as mail:
                result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,400,result.text);notify.assert_not_called();mail.assert_not_called()
            runs=self.f.step_runs(source['id'],enrol['id']);self.assertEqual(runs[-1][-1]['provider_attempt_state'],'not_sent')
