import base64,json,os,tempfile
from pathlib import Path
from unittest.mock import patch
import shortuuid
from cryptography.fernet import Fernet
import test_base
from api import replies as r, automations as a, customer_connections as c
from api import provider_transport as transport
import test_automation_cross_enrolment as fixtures

class TestReplies(test_base.TestBase):
    create=fixtures.TestCrossAutomationEnrolment.create
    enrol=fixtures.TestCrossAutomationEnrolment.enrol
    end=fixtures.TestCrossAutomationEnrolment.end
    step=fixtures.TestCrossAutomationEnrolment.step
    state=fixtures.TestCrossAutomationEnrolment.state
    headers=fixtures.TestCrossAutomationEnrolment.headers
    def setUp(self):
        super().setUp();self.cid=self.user_cookie['cid'];self.db.set_cid(self.cid)
        self.ids=[];self.contacts=[];self.connection=shortuuid.uuid()
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        key=Path(self.temp.name)/'key';key.write_bytes(Fernet.generate_key());key.chmod(0o600)
        env=patch.dict(os.environ,{'CUSTOMER_CONNECTIONS_KEY_FILE':str(key)});env.start();self.addCleanup(env.stop)
        self.original=c.current(self.db,self.cid,'postmark')
        self.db.execute("delete from customer_connections where owner_cid=%s and provider='postmark'",self.cid)
        config=dict(c.DEFAULTS['postmark'],username='fixture-token')
        secret=c.seal(self.cid,self.connection,'postmark',config,'fixture-token')
        self.db.execute('insert into customer_connections(id,owner_cid,provider,revision,config,secret) values(%s,%s,%s,1,%s,%s)',self.connection,self.cid,'postmark',config,secret)
        self.db.execute('insert into automation_reply_settings(cid,connection_id,data) values(%s,%s,%s) on conflict(cid) do update set connection_id=excluded.connection_id,data=excluded.data',self.cid,self.connection,{'inbound_address':'fixture@inbound.postmarkapp.com'})
        self.addCleanup(self.cleanup)
    def cleanup(self):
        for table in ('automation_replies','automation_reply_routes','automation_reply_settings'):
            self.db.execute('delete from '+table+' where cid=%s',self.cid)
        self.db.execute('delete from automation_email_events where cid=%s and automation_id=any(%s)',self.cid,self.ids)
        self.db.execute('delete from automation_emails where cid=%s and automation_id=any(%s)',self.cid,self.ids)
        self.db.execute("delete from customer_connections where owner_cid=%s and provider='postmark'",self.cid)
        if self.original:
            ident,revision,config,secret=self.original
            self.db.execute('insert into customer_connections(id,owner_cid,provider,revision,config,secret) values(%s,%s,%s,%s,%s,%s)',ident,self.cid,'postmark',revision,config,secret)
        self.db.execute('delete from automation_trigger_events where cid=%s and contact_id=any(%s)',self.cid,self.contacts)
        self.db.execute(f'delete from contacts."contact_values_{self.cid}" where contact_id=any(%s)',self.contacts)
        fixtures.TestCrossAutomationEnrolment.cleanup(self)
    def route(self,doc=None,enrol=None,tags=None):
        doc=doc or self.create([{'id':'wait','type':'wait_duration','label':'Wait','duration':{'days':2,'hours':0,'minutes':0}},self.end()])
        enrol=enrol or self.enrol(doc)
        email={'id':shortuuid.uuid(),'name':'Resource offer','track_replies':True,'reply_tags':tags or []}
        self.db.execute('insert into automation_emails(id,cid,automation_id,data) values(%s,%s,%s,%s)',email['id'],self.cid,doc['id'],{'name':'Resource offer','subject':'Offer'})
        address=r.route_reply(self.db,self.cid,doc,email,enrol,{'id':'send'},shortuuid.uuid(),'owner@example.invalid','Owner <owner@example.invalid>')
        return doc,enrol,email,address
    def inbound(self,address,sender,extra=None,auth=True):
        doc={'OriginalRecipient':address,'From':sender,'MessageID':'fixture-message-id','Subject':'Gift please','TextBody':'YES','Headers':[]}
        doc.update(extra or {})
        headers={'Authorization':'Basic '+base64.b64encode((self.connection+':'+r.password(self.cid,self.connection)).encode()).decode()} if auth else {}
        return self.simulate_post('/api/customer-replies/'+self.connection,json=doc,headers=headers)
    def test_real_callback_contract_attributes_reply_forwards_and_deduplicates(self):
        doc,enrol,email,address=self.route(tags=['requested_gift'])
        with patch.object(transport,'postmark_submit',return_value={'accepted':True}) as send:
            response=self.inbound(address,enrol['contact_email']);self.assertEqual(response.status_code,200,response.text)
            replay=self.inbound(address,enrol['contact_email'],{'TextBody':'changed replay','From':'other@example.invalid'})
            self.assertEqual(replay.status_code,200,replay.text);self.assertEqual(send.call_count,1)
            wire=send.call_args.args[2];self.assertIn(b'Reply-To: '+enrol['contact_email'].encode(),wire)
            self.assertIn(b'To: owner@example.invalid',wire);self.assertIn(b'YES',wire);self.assertNotIn(b'changed replay',wire)
        self.assertTrue(r.has_reply(self.db,self.cid,doc['id'],enrol,email['id']))
        self.assertFalse(r.has_reply(self.db,self.cid,doc['id'],enrol,'different-email'))
        self.assertEqual(self.db.single("select count(*) from automation_email_events where cid=%s and event_type='reply'",self.cid),1)
        self.assertTrue(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'requested_gift'))
        self.assertEqual(self.state(enrol)['status'],'ready') # Tracking alone does not stop.
    def test_automatic_and_unrelated_sender_replies_forward_without_qualifying(self):
        doc,enrol,email,address=self.route()
        for index,extra in enumerate([{'Headers':[{'Name':'Auto-Submitted','Value':'auto-replied'}]},{'From':'someone-else@example.invalid'}]):
            extra['MessageID']='ignored-'+str(index)
            with patch.object(transport,'postmark_submit',return_value={'accepted':True}):
                response=self.inbound(address,enrol['contact_email'],extra);self.assertEqual(response.status_code,200,response.text)
        self.assertFalse(r.has_reply(self.db,self.cid,doc['id'],enrol))
    def test_authentication_and_unknown_route_do_not_change_contacts_or_send(self):
        doc,enrol,email,address=self.route()
        with patch.object(transport,'postmark_submit') as send:
            self.assertEqual(self.inbound(address,enrol['contact_email'],auth=False).status_code,401)
            self.assertEqual(self.inbound('fixture+'+'x'*24+'@inbound.postmarkapp.com',enrol['contact_email']).status_code,200)
            send.assert_not_called()
        self.assertEqual(self.db.single('select count(*) from automation_replies where cid=%s',self.cid),0)
    def test_reply_stops_waiting_contact_and_linked_engage_but_not_unrelated_workflow(self):
        excite,enrol,email,address=self.route();engage=self.create();other=self.create()
        current=self.enrol(engage,enrol['contact_email']);unrelated=self.enrol(other,enrol['contact_email'])
        for doc,sources in [(excite,[]),(engage,[excite['id']])]:
            self.db.automations.patch(doc['id'],{'published':{**doc['published'],'stop_on_reply':True,'reply_stop_sources':sources}})
        self.step(excite,enrol);self.assertEqual(self.state(enrol)['status'],'waiting')
        with patch.object(transport,'postmark_submit',return_value={'accepted':True}):
            response=self.inbound(address,enrol['contact_email']);self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.state(enrol)['status'],'exited');self.assertEqual(self.state(current)['status'],'exited')
        self.assertEqual(self.state(unrelated)['status'],'ready')
        self.assertEqual(self.state(enrol)['exit_metadata']['rule_type'],'replied')
    def test_reply_conditions_use_current_enrolment_and_specific_email(self):
        doc,enrol,email,address=self.route()
        with patch.object(transport,'postmark_submit',return_value={'accepted':True}):self.inbound(address,enrol['contact_email'])
        condition={'type':'replied_email','automation_email_id':email['id']}
        result=a._evaluate_automation_condition_item(self.db,self.cid,doc['id'],enrol['id'],enrol['contact_id'],condition,0)
        self.assertTrue(result['result'])
        result=a._evaluate_automation_condition_item(self.db,self.cid,doc['id'],'new-enrolment',enrol['contact_id'],condition,0)
        self.assertFalse(result['result'])
        result=a._evaluate_automation_condition_item(self.db,self.cid,doc['id'],enrol['id'],enrol['contact_id'],{'type':'not_replied_email'},0)
        self.assertFalse(result['result'])
    def test_definite_failure_retries_but_uncertain_forward_never_blindly_resends(self):
        doc,enrol,email,address=self.route()
        with patch.object(transport,'postmark_submit',side_effect=transport.TransportError('unavailable',retryable=True)):
            self.assertEqual(self.inbound(address,enrol['contact_email']).status_code,503)
        with patch.object(transport,'postmark_submit',side_effect=transport.TransportError('uncertain',uncertain=True)) as send:
            self.assertEqual(self.inbound(address,enrol['contact_email']).status_code,200)
            self.assertEqual(self.inbound(address,enrol['contact_email']).status_code,200)
            self.assertEqual(send.call_count,1)
        self.assertEqual(self.db.single('select data->>\'forward_status\' from automation_replies where cid=%s',self.cid),'uncertain')
    def test_setup_preserves_existing_inbound_integration_and_confirms_new_routing(self):
        headers={**self.headers(),c.ACTION_HEADER:'1'}
        with patch.object(r,'get_webroot',return_value='https://esp.example.com'),patch.object(r,'postmark_api',return_value={'InboundAddress':'fixture@inbound.postmarkapp.com','InboundHookUrl':'https://existing.example.com/hook'}) as api:
            response=self.simulate_post('/api/customer-connections/postmark/replies',headers=headers,json={'revision':1})
            self.assertEqual(response.status_code,409);self.assertEqual(api.call_count,1)
        credential=r.password(self.cid,self.connection)
        target='https://'+self.connection+':'+credential+'@esp.example.com/api/customer-replies/'+self.connection
        server={'InboundAddress':'fixture@inbound.postmarkapp.com','InboundHookUrl':''}
        with patch.object(r,'get_webroot',return_value='https://esp.example.com'),patch.object(r,'postmark_api',side_effect=[server,{},dict(server,InboundHookUrl=target)]) as api:
            response=self.simulate_post('/api/customer-connections/postmark/replies',headers=headers,json={'revision':1})
            self.assertEqual(response.status_code,200,response.text);self.assertNotIn(credential,response.text)
            self.assertEqual(api.call_args_list[1].args[1],'PUT')

    def test_normal_sender_uses_tracked_replyto_and_reply_branch_rejoins(self):
        doc=self.create(publish=False)
        offer=self.user_post('/api/automations/'+doc['id']+'/emails',json={'name':'Offer','subject':'Would you like a gift?',
            'fromname':'Owner','fromemail':'owner@example.invalid','returnpath':'owner@example.invalid','rawText':'<p>Reply for a gift.</p>'})
        gift=self.user_post('/api/automations/'+doc['id']+'/emails',json={'name':'Gift','subject':'Your gift',
            'fromname':'Owner','fromemail':'owner@example.invalid','returnpath':'owner@example.invalid','rawText':'<p>Your requested resource.</p>'})
        nodes=[{'id':'offer','type':'send_email','label':'Offer','automation_email_id':offer['id']},
            {'id':'wait','type':'wait_duration','label':'Wait two days','duration':{'days':2,'hours':0,'minutes':0}},
            {'id':'check','type':'if_conditions','label':'Has replied?','condition':{'mode':'all','items':[{'type':'replied_email','automation_email_id':offer['id']}]},'yes_node_id':'gift','no_node_id':'joined'},
            {'id':'gift','type':'send_email','label':'Send gift','automation_email_id':gift['id']},
            {'id':'joined','type':'add_tag','label':'Rejoined','draft_tag':'reply_branch_joined'},self.end()]
        self.user_patch('/api/automations/'+doc['id'],json={'draft':{'nodes':nodes}})
        doc=self.user_post('/api/automations/'+doc['id']+'/publish')
        for should_reply in (True,False):
            enrol=self.enrol(doc)
            with patch.object(a,'_automation_execution_route',return_value={'id':'owned-route'}),patch.object(a,'send_backend_mail') as sender:
                result=self.step(doc,enrol)
                address=sender.call_args.args[7]
                self.assertIn('+',address);self.assertTrue(address.endswith('@inbound.postmarkapp.com'))
                self.step(doc,enrol) # Begin the real two-day wait.
                if should_reply:
                    with patch.object(transport,'postmark_submit',return_value={'accepted':True}):
                        response=self.inbound(address,enrol['contact_email'],{'MessageID':'branch-'+enrol['id']})
                        self.assertEqual(response.status_code,200,response.text)
                a._run_next_automation_enrolment(self.db,self.cid,doc['id'],enrol['id'],skip_wait=True)
                decision=self.step(doc,enrol)
                self.assertEqual(decision['enrolment']['current_node_id'],'gift' if should_reply else 'joined')
                if should_reply:self.step(doc,enrol)
                self.step(doc,enrol)
                self.assertTrue(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'reply_branch_joined'))
                self.assertEqual(sender.call_count,2 if should_reply else 1)

    def test_existing_reply_address_survives_later_inbound_setting_changes(self):
        doc,enrol,email,address=self.route()
        self.db.execute('update automation_reply_settings set data=%s where cid=%s',{'inbound_address':'changed@inbound.postmarkapp.com'},self.cid)
        with patch.object(transport,'postmark_submit',return_value={'accepted':True}) as sender:
            response=self.inbound(address,enrol['contact_email']);self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(sender.call_count,1)
        self.assertTrue(r.has_reply(self.db,self.cid,doc['id'],enrol))

    def test_wrong_inbound_prefix_and_malformed_attachments_do_not_record_reply(self):
        doc,enrol,email,address=self.route()
        with patch.object(transport,'postmark_submit') as sender:
            response=self.inbound(address.replace('fixture+','unrelated+'),enrol['contact_email'])
            self.assertEqual(response.status_code,200)
            response=self.inbound(address,enrol['contact_email'],{'Attachments':[{'Name':'bad','Content':'not base64'}]})
            self.assertEqual(response.status_code,400)
            sender.assert_not_called()
        self.assertFalse(r.has_reply(self.db,self.cid,doc['id'],enrol))

    def test_changed_contact_identity_is_forwarded_without_automation_side_effects(self):
        doc,enrol,email,address=self.route(tags=['requested_gift'])
        self.db.execute(f'update contacts."contacts_{self.cid}" set email=%s where contact_id=%s','changed-'+enrol['contact_email'],enrol['contact_id'])
        with patch.object(transport,'postmark_submit',return_value={'accepted':True}) as sender:
            response=self.inbound(address,enrol['contact_email']);self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(sender.call_count,1)
        self.assertFalse(r.has_reply(self.db,self.cid,doc['id'],enrol))
        self.assertFalse(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'requested_gift'))
