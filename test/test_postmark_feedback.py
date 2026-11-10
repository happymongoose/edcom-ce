import base64,json,unittest
from unittest.mock import patch
import shortuuid
import test_automation_providers as provider_fixtures
from api import customer_connections as c,postmark_feedback as feedback

class TestPostmarkFeedback(unittest.TestCase):
    def setUp(self):
        self.p=provider_fixtures.TestAutomationProviders();self.p.setUp();self.f=self.p.f;self.db=self.p.db;self.cid=self.p.cid
        self.source=self.p.workflow('postmark');self.email,self.enrol=self.p.enrol(self.source)
        with patch('api.provider_transport.postmark_submit',return_value={'accepted':True,'delivery_confirmed':False}):
            result=self.f.run_next(self.source['id'],self.enrol['id']);self.assertEqual(result.status_code,200,result.text)
        self.run=result.json['step_run'];self.ident=self.p.ids['postmark']
        self.headers={'Authorization':'Basic '+base64.b64encode((self.ident+':'+feedback.password(self.cid,self.ident)).encode()).decode()}
        self.doc={'RecordType':'Delivery','MessageID':'owned-postmark-message','Recipient':self.email,'MessageStream':'outbound','Metadata':{'edcom_run_id':self.run['id'],'edcom_tracking_id':self.run['provider_tracking_id']}}
    def tearDown(self):self.p.tearDown()
    def post(self,doc=None,headers=None,ident=None):
        return self.f.simulate_post('/api/customer-postmark-feedback/'+(ident or self.ident),json=doc or self.doc,headers=self.headers if headers is None else headers)
    def data(self):return self.db.single('select data from automation_step_runs where id=%s and cid=%s',self.run['id'],self.cid)
    def test_authenticated_delivery_is_owned_idempotent_and_not_an_extra_send(self):
        for expected in ('applied','duplicate'):
            result=self.post();self.assertEqual(result.status_code,200,result.text);self.assertEqual(result.json['status'],expected)
        data=self.data();self.assertTrue(data['delivery_confirmed']);self.assertEqual(data['provider_delivery_status'],'delivered')
        self.assertEqual(self.db.single("select sum(send) from hourstats where cid=%s and campid=%s and sinkid='postmark'",self.cid,self.run['id']),1)
        self.assertNotIn(self.headers['Authorization'],result.text)
    def test_wrong_auth_foreign_connection_and_wrong_message_scope_have_no_effect(self):
        for headers in ({},{'Authorization':'Basic bad-base64'},{'Authorization':'Basic '+base64.b64encode((self.ident+':wrong').encode()).decode()}):
            self.assertEqual(self.post(headers=headers).status_code,403)
        self.assertEqual(self.post(ident=shortuuid.uuid()).status_code,403)
        for changed in ({'Recipient':'someone-else@example.com'},{'Metadata':{**self.doc['Metadata'],'edcom_tracking_id':'wrong'}},{'MessageStream':'other'}):
            self.assertEqual(self.post({**self.doc,**changed}).status_code,403)
        self.assertFalse(self.data()['delivery_confirmed']);self.assertFalse(self.data().get('provider_feedback'))
    def test_missing_edcom_identity_in_provider_verify_payload_is_ignored(self):
        result=self.post({'RecordType':'Delivery','MessageID':'provider-test','Recipient':'example@example.com'});self.assertEqual(result.status_code,200,result.text);self.assertEqual(result.json['status'],'ignored');self.assertFalse(self.data()['delivery_confirmed'])
    def test_hard_bounce_and_complaint_suppress_only_the_matching_contact(self):
        control,_=self.f.create_contact()
        for record,typ,field in (('Bounce','HardBounce','bounced'),('SpamComplaint',None,'complained')):
            doc={**self.doc,'RecordType':record,'Email':self.email}
            if typ:doc['Type']=typ
            result=self.post(doc);self.assertEqual(result.status_code,200,result.text)
            self.assertTrue(self.db.single('select '+field+' from unsublogs where cid=%s and email=%s',self.cid,self.email))
            self.assertEqual(self.post(doc).json['status'],'duplicate')
        self.assertFalse(self.db.single('select true from unsublogs where cid=%s and email=%s and (bounced or complained or unsubscribed)',self.cid,control))
        self.assertEqual(self.db.row("select sum(send),sum(hard),sum(complaint) from hourstats where cid=%s and campid=%s and sinkid='postmark'",self.cid,self.run['id']),(1,1,1))
    def test_smtp_configuration_error_is_recorded_without_withdrawing_consent(self):
        result=self.post({**self.doc,'RecordType':'Bounce','Type':'SMTPApiError','Email':self.email});self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(self.data()['provider_delivery_status'],'provider_error')
        self.assertEqual(self.db.single("select sum(err) from hourstats where cid=%s and campid=%s and sinkid='postmark'",self.cid,self.run['id']),1)
        self.assertEqual(self.db.single("select sum(soft+hard+complaint) from hourstats where cid=%s and campid=%s and sinkid='postmark'",self.cid,self.run['id']),0)
        self.assertFalse(self.db.single('select true from unsublogs where cid=%s and email=%s and (bounced or complained or unsubscribed)',self.cid,self.email))
    def test_feedback_can_settle_uncertain_receipt_without_resuming_the_journey(self):
        self.db.execute('update automation_step_runs set data=data||%s where id=%s',{'provider_attempt_state':'uncertain','email_delivery_status':'uncertain','sent':False},self.run['id'])
        self.db.execute('update automation_enrolments set data=data||%s where id=%s',{'status':'held'},self.enrol['id'])
        self.assertEqual(self.post().status_code,200)
        self.assertTrue(self.data()['sent']);self.assertEqual(self.data()['provider_attempt_state'],'accepted')
        self.assertEqual(self.f.enrolment_data(self.enrol['id'])['status'],'held')
        self.assertEqual(self.db.single("select sum(send) from hourstats where cid=%s and campid=%s",self.cid,self.run['id']),1)
    def test_one_way_webhook_setup_is_explicit_session_owned_and_excluded_from_get(self):
        headers={**self.f.headers(),c.ACTION_HEADER:'1'}
        result=self.f.simulate_post('/api/customer-connections/postmark/webhook-setup',json={'revision':1},headers=headers)
        self.assertEqual(result.status_code,200,result.text);self.assertEqual(result.json['password'],feedback.password(self.cid,self.ident));self.assertTrue(result.json['url'].startswith('https://'))
        self.assertNotIn(result.json['password'],self.f.simulate_get('/api/customer-connections',headers=self.f.headers()).text)
        self.assertNotIn('owned-smtp-secret',result.text);self.assertNotIn('@',result.json['url']);self.assertNotIn('?',result.json['url'])
        self.assertEqual(self.f.simulate_post('/api/customer-connections/postmark/webhook-setup',json={'revision':2},headers=headers).status_code,409)
        self.assertEqual(self.f.simulate_post('/api/customer-connections/postmark/webhook-setup',json={'revision':1},headers=self.f.headers()).status_code,403)
    def test_second_provider_message_id_cannot_replace_the_first(self):
        self.assertEqual(self.post().status_code,200)
        self.assertEqual(self.post({**self.doc,'MessageID':'foreign-message','RecordType':'Bounce','Type':'HardBounce','Email':self.email}).status_code,403)
        self.assertEqual(self.data()['provider_message_id'],'owned-postmark-message')
    def test_body_limits_and_private_logging_apply_to_public_callbacks(self):
        with patch('api.app.log') as log:
            malformed=self.f.simulate_post('/api/customer-postmark-feedback/'+self.ident,body='{private callback malformed',headers={**self.headers,'Content-Type':'application/json'})
            self.assertEqual(malformed.status_code,400)
            oversized=self.f.simulate_post('/api/customer-postmark-feedback/'+self.ident,json={**self.doc,'Details':'x'*(128*1024)},headers=self.headers)
            self.assertEqual(oversized.status_code,400)
            self.assertNotIn('private callback malformed',repr(log.mock_calls));self.assertNotIn(self.headers['Authorization'],repr(log.mock_calls))
    def test_soft_bounce_updates_owned_counter_once_without_suppressing(self):
        doc={**self.doc,'RecordType':'Bounce','Type':'SoftBounce','Email':self.email}
        self.assertEqual(self.post(doc).json['status'],'applied');self.assertEqual(self.post(doc).json['status'],'duplicate')
        self.assertEqual(self.db.row("select sum(send),sum(soft),sum(hard),sum(complaint) from hourstats where cid=%s and campid=%s and sinkid='postmark'",self.cid,self.run['id']),(1,1,0,0))
        self.assertFalse(self.db.single('select true from unsublogs where cid=%s and email=%s and (bounced or complained or unsubscribed)',self.cid,self.email))
    def test_late_delivery_or_transient_feedback_cannot_hide_a_permanent_complaint(self):
        for changed in ({'RecordType':'SpamComplaint','Email':self.email},{'RecordType':'Bounce','Type':'HardBounce','Email':self.email},{'RecordType':'Bounce','Type':'SoftBounce','Email':self.email},{'RecordType':'Delivery'}):
            result=self.post({**self.doc,**changed});self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(self.data()['provider_delivery_status'],'complaint')
        self.assertTrue(self.data()['delivery_confirmed'])
        self.assertEqual(self.db.row("select sum(send),sum(soft),sum(hard),sum(complaint) from hourstats where cid=%s and campid=%s and sinkid='postmark'",self.cid,self.run['id']),(1,1,1,1))
