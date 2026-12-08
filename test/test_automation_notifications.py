import copy,json,unittest
from unittest.mock import patch
from email import policy
from email.parser import BytesParser
import shortuuid
import test_automation_providers as base
from api import automations as a,automation_notifications as n,provider_transport as t

class TestAutomationNotifications(unittest.TestCase):
    def setUp(self):
        self.p=base.TestAutomationProviders();self.p.setUp();self.f=self.p.f;self.db=self.p.db;self.cid=self.p.cid
        self.f.add_verified_sender_domain();self.db.set_cid(None);self.f.assign_single_debug_route();self.db.set_cid(self.cid)
    def tearDown(self):
        self.db.set_cid(None);self.p.tearDown();self.p.doCleanups()
    def node(self,provider='edcom',**extra):
        return {'id':'notify','type':'notify_email','label':'Notify the team','recipient_email':'team@example.net','fromname':'Team alerts','fromemail':'alerts@example.com','replyto':'help@example.com','subject':'Scorecard {{Email}} ✓','message':'Completed by {{Email}}\nHello {{First Name,default=there}} <literal>','delivery_service':provider,**({'provider_connection_id':self.p.ids['postmark']} if provider=='postmark' else {}),**extra}
    def workflow(self,provider='edcom',nodes=None):
        result=self.f.create_automation(nodes=nodes or [self.node(provider)]);self.assertIn('published',result,result)
        self.f.addCleanup(self.f.cleanup,result['id'])
        return result
    def run_notification(self,source):
        email,enrol=self.p.enrol(source);return email,enrol,self.f.run_next(source['id'],enrol['id'])
    def test_existing_contact_notification_continues_after_republication(self):
        for provider in ('edcom','postmark'):
            with self.subTest(provider=provider):
                source=self.workflow(provider);email,enrol=self.p.enrol(source)
                published=self.p.publish(source['id'])
                transport=('api.automation_notifications.send_backend_mail' if provider=='edcom'
                    else 'api.provider_transport.postmark_submit')
                with patch(transport,return_value={'accepted':True}) as send:
                    result=self.f.run_next(source['id'],enrol['id'])
                self.assertEqual(result.status_code,200,result.text);send.assert_called_once()
                self.assertEqual(result.json['enrolment']['status'],'completed')
                self.assertEqual(result.json['step_run']['published_revision'],published['published_revision'])
    def test_velocity_real_executor_uses_fixed_recipient_personalization_and_untracked_handoff(self):
        source=self.workflow();email,enrol=self.p.enrol(source)
        with patch('api.automation_notifications.send_backend_mail',return_value=False) as send:
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,200,result.text)
        args=send.call_args.args;kw=send.call_args.kwargs
        self.assertEqual(args[8:10],('team@example.net','team@example.net'));self.assertIn(email,args[10]);self.assertIn(email,args[3]);self.assertIn('&lt;literal&gt;',args[3])
        self.assertEqual(kw['campid'],result.json['step_run']['id']);self.assertTrue(kw['untracked_recipient']);self.assertEqual(kw['source_type'],'automation_notification')
        self.assertEqual(result.json['enrolment']['status'],'completed');self.assertEqual(result.json['step_run']['recipient_email'],'team@example.net')
        self.assertFalse(self.db.single('select count(*) from automation_email_events where cid=%s',self.cid))
        self.assertFalse(self.db.single('select count(*) from contacts."contacts_'+self.cid+'" where email=%s','team@example.net'))
    def test_postmark_mime_contains_contact_but_only_team_recipient_and_no_contact_tracking(self):
        source=self.workflow('postmark');email,enrol=self.p.enrol(source)
        with patch('api.provider_transport.postmark_submit',return_value={'accepted':True,'delivery_confirmed':False}) as send,patch('api.automation_notifications.send_backend_mail') as native:
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,200,result.text);native.assert_not_called()
        config,secret,wire,sender,recipient=send.call_args.args;msg=BytesParser(policy=policy.default).parsebytes(wire)
        self.assertEqual(recipient,'team@example.net');self.assertEqual(msg['To'],recipient);self.assertEqual(msg['Reply-To'],'help@example.com');self.assertEqual(sender,'alerts@example.com')
        self.assertIn(email,str(msg['Subject']));self.assertIn('✓',str(msg['Subject']));self.assertIn(email,msg.get_body(preferencelist=('plain',)).get_content())
        self.assertIn('&lt;literal&gt;',msg.get_body(preferencelist=('html',)).get_content());self.assertFalse(msg.defects)
        self.assertIsNone(msg['Cc']);self.assertIsNone(msg['Bcc']);self.assertIsNone(msg['List-Unsubscribe']);self.assertEqual(msg['X-PM-TrackOpens'],'false');self.assertEqual(msg['X-PM-TrackLinks'],'None')
        self.assertNotIn('/l?',wire.decode());self.assertNotIn('/replies/',wire.decode());self.assertFalse(result.json['step_run']['delivery_confirmed'])
        journey=self.f.user_get('/api/automations/'+source['id']+'/enrolments/'+enrol['id']+'/journey');self.assertEqual(journey['history'][0]['recipient_email'],'team@example.net')
    def test_invalid_fixed_addresses_headers_and_content_rejected_without_sending(self):
        for extra in ({'recipient_email':'{{Email}}'},{'recipient_email':'one@example.com,two@example.com'},{'recipient_email':'x@example.com\r\nBcc: y@example.com'}, {'fromemail':'Name <x@example.com>'},{'replyto':'bad'},{'recipient_email':'a@-example.com'},{'subject':'Hello\nBcc: other'},{'message':' '},{'fromname':'{{Email}}'},{'delivery_service':'smtp'}):
            with self.subTest(extra=extra),self.assertRaises(a.falcon.HTTPBadRequest):n.validate(self.db,self.cid,self.node(**extra))
    def test_schema_and_publish_reject_malformed_node_and_foreign_postmark_connection(self):
        source=self.f.create_automation();node=self.node('postmark',provider_connection_id='foreign-connection')
        self.f.user_patch('/api/automations/'+source['id'],json={'draft':{'nodes':[node]}})
        impact=self.f.user_get('/api/automations/'+source['id']+'/publish-impact');self.assertTrue(impact['blockers'])
        node=self.node();node['unexpected_secret']='never-store'
        result=self.f.simulate_patch('/api/automations/'+source['id'],json={'draft':{'nodes':[node]}},headers=self.f.headers());self.assertEqual(result.status_code,400,result.text)
    def test_sender_verification_is_checked_again_at_execution(self):
        source=self.workflow();email,enrol=self.p.enrol(source)
        self.db.execute("update clientdkim set data=data||%s where cid=%s",{'verified':False},self.cid)
        with patch('api.automation_notifications.send_backend_mail') as send:
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,400,result.text);send.assert_not_called()
    def test_native_header_like_values_are_cleaned_and_nested_contact_tokens_not_reinterpreted(self):
        subject,message,body=n.content(self.node(),{'Email':'contact@example.com\nBcc: evil@example.com','First Name':'<script>{{Email}}</script>'})
        self.assertNotIn('\n',subject);self.assertNotIn('<script>',body);self.assertIn('&#123;&#123;Email&#125;&#125;',body)
        with self.assertRaises(a.falcon.HTTPBadRequest):n.content(self.node(),{'Email':'{{Email}}'})
    def test_uncertain_handoffs_are_held_for_both_providers_and_not_replayed(self):
        for provider in ('edcom','postmark'):
            source=self.workflow(provider);email,enrol=self.p.enrol(source)
            target='api.automation_notifications.send_backend_mail' if provider=='edcom' else 'api.provider_transport.postmark_submit'
            error=OSError('owned socket interruption') if provider=='edcom' else t.TransportError('submission_uncertain',uncertain=True)
            with patch(target,side_effect=error) as send:
                first=self.f.run_next(source['id'],enrol['id']);self.assertEqual(first.status_code,400,first.text)
                self.assertEqual(self.f.enrolment_data(enrol['id'])['status'],'held')
                self.db.execute('update automation_enrolments set data=data||%s where cid=%s and id=%s',{'status':'ready'},self.cid,enrol['id'])
                second=self.f.run_next(source['id'],enrol['id']);self.assertEqual(second.status_code,400,second.text);self.assertEqual(send.call_count,1)
    def test_accepted_notification_with_ack_failure_is_not_duplicated(self):
        source=self.workflow();email,enrol=self.p.enrol(source)
        with patch('api.automation_notifications.send_backend_mail',return_value=False) as send:
            with patch('api.automations._advance_claimed_enrolment',side_effect=a.falcon.HTTPBadRequest(title='Owned acknowledgement failure')):
                self.assertEqual(self.f.run_next(source['id'],enrol['id']).status_code,400)
            self.db.execute('update automation_enrolments set data=data||%s where cid=%s and id=%s',{'status':'ready'},self.cid,enrol['id'])
            second=self.f.run_next(source['id'],enrol['id']);self.assertEqual(second.status_code,200,second.text);self.assertEqual(send.call_count,1)
        self.assertTrue(second.json['step_run']['provider_duplicate_avoided'])
    def test_preflight_reports_configuration_and_missing_route_without_sending(self):
        source=self.workflow();self.f.assign_company_routes([])
        with patch('api.automation_notifications.send_backend_mail') as send:
            result=self.f.preflight(source['id']);self.assertFalse(result['ready']);self.assertEqual(result['nodes'][0]['type'],'notify_email');send.assert_not_called()
    def test_debug_backend_receives_team_notification_without_contact_enrolment_side_effect(self):
        source=self.workflow();email,enrol,result=self.run_notification(source);self.assertEqual(result.status_code,200,result.text)
        row=self.db.row("select data from debug_email_logs where cid=%s and data->>'source_type'='automation_notification'",self.cid)
        self.assertIsNotNone(row)
    def test_pause_and_unsubscribe_prevent_handoff(self):
        source=self.workflow();email,enrol=self.p.enrol(source);self.f.user_post('/api/automations/'+source['id']+'/pause')
        with patch('api.automation_notifications.send_backend_mail') as send:
            self.assertEqual(self.f.run_next(source['id'],enrol['id']).status_code,400);send.assert_not_called()
    def test_actual_native_request_has_only_fixed_team_destination(self):
        self.db.set_cid(None);route=self.f.create_policy_sink_route();self.f.assign_company_routes([route]);self.db.set_cid(self.cid)
        self.db.execute('update sinks set data=data||%s where id=%s',{'url':'http://127.0.0.1:9000'},self.f.created_sink_ids[-1])
        source=self.workflow();email,enrol=self.p.enrol(source)
        from unittest.mock import MagicMock
        response=MagicMock();response.status_code=200
        with patch('api.shared.send.get_frontend_params',return_value=(False,'images','',{},'utf-8','utf-8',True)),patch('api.shared.send.requests.post',return_value=response) as post:
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(post.call_count,1);self.assertTrue(post.call_args.args[0].endswith('/send-lists'));payload=post.call_args.kwargs['json']
        from api.shared.utils import MPDictReader
        from io import BytesIO
        import base64
        self.assertEqual(list(MPDictReader(BytesIO(base64.b64decode(payload['listdata'])))),[{'Email':'team@example.net'}])
        self.assertEqual(payload['deliveryclass'],'transactional');self.assertEqual(payload['domaincounts'],{'example.net':1})
        self.assertNotIn('cc',payload);self.assertNotIn('bcc',payload);self.assertNotIn('List-Unsubscribe',payload['headers']);self.assertNotIn('Cc:',payload['headers']);self.assertNotIn('Bcc:',payload['headers']);self.assertIn(email,payload['template'])
    def test_normal_processor_executes_notification_then_continues(self):
        source=self.workflow(nodes=[self.node(),{'id':'end','type':'exit','label':'Finish'}]);email,enrol=self.p.enrol(source);self.f.set_customer_automation_processing(True)
        with patch('api.automation_notifications.send_backend_mail',return_value=False) as send:
            result=self.f.process_enrolments(automation_id=source['id']);self.assertTrue(result);self.assertEqual(send.call_count,1)
            self.assertEqual(self.f.enrolment_data(enrol['id'])['current_node_id'],'end')
            self.f.process_enrolments(automation_id=source['id']);self.assertEqual(send.call_count,1)
            self.assertEqual(self.f.enrolment_data(enrol['id'])['status'],'exited')

    def test_notification_does_not_fall_back_to_other_bulk_providers_or_claim_demo_delivery(self):
        from api.shared.send import send_backend_mail,MailNotSentError
        args=(self.db,self.cid,{},'<p>Owned</p>','alerts@example.com','alerts@example.com','example.com','alerts@example.com','team@example.net','team@example.net','Owned')
        with patch('api.shared.send.get_frontend_params',return_value=(True,'images','',{},'utf-8','utf-8',True)),self.assertRaises(MailNotSentError):
            send_backend_mail(*args,untracked_recipient=True)
        with patch('api.shared.send.get_frontend_params',return_value=(False,'images','',{},'utf-8','utf-8',True)),patch('api.shared.send.choose_backend',return_value=({'id':'unused'},'ses')),self.assertRaises(MailNotSentError):
            send_backend_mail(*args[:2],{'cid':self.cid},*args[3:],untracked_recipient=True)

    def test_native_transport_feedback_is_owned_replay_safe_and_not_contact_engagement(self):
        unsubs_before=self.db.single('select count(*) from unsublogs where cid=%s',self.cid)
        self.db.set_cid(None);route=self.f.create_policy_sink_route();self.f.assign_company_routes([route]);self.db.set_cid(self.cid)
        sink_id=self.f.created_sink_ids[-1];sink=self.db.row('select cid,data from sinks where id=%s',sink_id)
        source=self.workflow();email,enrol=self.p.enrol(source)
        with patch('api.automation_notifications.send_backend_mail',return_value=False):
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,200,result.text)
        rid=result.json['step_run']['id'];batch=shortuuid.uuid().lower().encode().hex()[:32]
        doc={'format':1,'batch_id':batch,'accesskey':sink[1]['accesskey'],'events':[{'t':'send','c':rid,'e':'team@example.net','n':1,'s':self.f.created_policy_ids[-1],'i':'192.0.2.1','d':'example.net'}],'statevents':[]}
        first=self.f.simulate_post('/api/events/'+sink_id,json=doc);self.assertEqual(first.status_code,200,first.text)
        again=self.f.simulate_post('/api/events/'+sink_id,json=doc);self.assertEqual(again.status_code,200,again.text)
        self.assertEqual(self.db.single("select sum(send) from hourstats where campid=%s and campcid=%s",rid,self.cid),1)
        data=self.db.single('select data from automation_step_runs where id=%s',rid);self.assertTrue(data['delivery_confirmed']);self.assertEqual(data['provider_delivery_status'],'delivered')
        self.assertFalse(self.db.single('select count(*) from automation_email_events where cid=%s',self.cid))
        bad=copy.deepcopy(doc);bad['batch_id']='b'*32;bad['events'][0].update(t='hard',e=email)
        rejected=self.f.simulate_post('/api/events/'+sink_id,json=bad);self.assertEqual(rejected.status_code,202,rejected.text);self.assertEqual(rejected.json['status'],'held')
        self.assertEqual(self.db.single('select count(*) from unsublogs where cid=%s',self.cid),unsubs_before)
        self.db.execute('delete from native_feedback_events where sink_id=%s',sink_id);self.db.execute('delete from native_feedback_batches where sink_id=%s',sink_id)
        self.db.execute('delete from hourstats where campid=%s',rid)
    def test_notification_feedback_rejects_foreign_provider_and_preserves_delivered_state(self):
        source=self.workflow('postmark');email,enrol=self.p.enrol(source)
        with patch('api.provider_transport.postmark_submit',return_value={'accepted':True}):
            result=self.f.run_next(source['id'],enrol['id']);self.assertEqual(result.status_code,200,result.text)
        rid=result.json['step_run']['id']
        with self.assertRaises(ValueError):n.native_feedback(self.db,{'cid':self.cid},rid,'send','team@example.net','')
        self.db.execute('update automation_step_runs set data=data||%s where id=%s',{'delivery_provider':'edcom','delivery_confirmed':True,'provider_delivery_status':'delivered'},rid)
        self.assertTrue(n.native_feedback(self.db,{'cid':self.cid},rid,'defer','team@example.net',''))
        self.assertEqual(self.db.single("select data->>'provider_delivery_status' from automation_step_runs where id=%s",rid),'delivered')
        with self.assertRaises(ValueError):n.native_feedback(self.db,{'cid':'foreign'},rid,'send','team@example.net','')
