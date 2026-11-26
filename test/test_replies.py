import json
from contextlib import contextmanager
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from unittest.mock import patch,MagicMock
import shortuuid
import test_base
from api import replies as r,reply_mailbox as m,automations as a,customer_connections as c
import test_automation_cross_enrolment as fixtures

class TestReplies(test_base.TestBase):
    create=fixtures.TestCrossAutomationEnrolment.create
    enrol=fixtures.TestCrossAutomationEnrolment.enrol
    end=fixtures.TestCrossAutomationEnrolment.end
    step=fixtures.TestCrossAutomationEnrolment.step
    state=fixtures.TestCrossAutomationEnrolment.state
    headers=fixtures.TestCrossAutomationEnrolment.headers
    def setUp(self):
        super().setUp();self.cid=self.user_cookie['cid'];self.db.set_cid(self.cid);self.ids=[];self.contacts=[]
        self.connection='a'*32
        self.cfg={'id':'b'*32,'reply_address':'replies@edcom.example.invalid','imap_host':'imap.example.invalid','smtp_host':'smtp.example.invalid','username':'central','secret':'PRIVATE'}
        mock=patch.object(m,'configuration',return_value=self.cfg);mock.start();self.addCleanup(mock.stop)
        self.db.execute('insert into automation_reply_settings(cid,connection_id,data) values(%s,%s,%s) on conflict(cid) do update set connection_id=excluded.connection_id,data=excluded.data',self.cid,self.connection,{'mode':'central_imap','mailbox_id':self.cfg['id'],'enabled':True,'revision':1})
        self.db.execute('insert into automation_reply_settings(cid,connection_id,data) values(%s,%s,%s) on conflict(cid) do update set connection_id=excluded.connection_id,data=excluded.data',m.CENTRAL,self.cfg['id'],{'mode':'central_imap_cursor','uid_validity':'1','last_uid':0})
        self.addCleanup(self.cleanup)
    def cleanup(self):
        for table in ('automation_replies','automation_reply_routes','automation_reply_settings'):
            self.db.execute('delete from '+table+' where cid=%s',self.cid)
        self.db.execute('delete from automation_reply_settings where cid=%s',m.CENTRAL)
        self.db.execute('delete from automation_email_events where cid=%s and automation_id=any(%s)',self.cid,self.ids)
        self.db.execute('delete from automation_emails where cid=%s and automation_id=any(%s)',self.cid,self.ids)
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
    def raw(self,address,sender,extra=None):
        extra=extra or {};msg=EmailMessage(policy=policy.SMTP)
        msg['From']=sender;msg['To']=address;msg['Message-ID']=extra.get('MessageID','<owned-reply@example.invalid>');msg['Subject']='Re: Gift'
        for header in extra.get('Headers',[]):msg[header['Name']]=header['Value']
        msg.set_content(extra.get('TextBody','NO — a human reply still counts.'))
        if extra.get('attachment'):msg.add_attachment(b'owned attachment',maintype='application',subtype='octet-stream',filename='owned.txt')
        return msg.as_bytes()
    def inbound(self,address,sender,extra=None):
        raw=self.raw(address,sender,extra)
        return m.ingest_headers(self.db,self.cfg,raw.split(b'\r\n\r\n',1)[0]+b'\r\n\r\n',1,'1',lambda:raw)
    def test_received_reply_attributes_tags_forwards_and_deduplicates(self):
        doc,enrol,email,address=self.route(tags=['requested_gift'])
        with patch.object(m,'smtp_forward',return_value='accepted') as send:
            self.assertEqual(self.inbound(address,enrol['contact_email'],{'attachment':True}),1)
            self.assertEqual(self.inbound(address,'other@example.invalid',{'TextBody':'changed replay'}),1)
            self.assertEqual(send.call_count,1)
            message=BytesParser(policy=policy.default).parsebytes(send.call_args.args[1])
            self.assertEqual(message['Reply-To'],enrol['contact_email']);self.assertEqual(message['To'],'owner@example.invalid')
            self.assertIn('via EDCOM Replies',message['From'])
            original=next(p for p in message.walk() if p.get_content_type()=='message/rfc822').get_payload(0)
            self.assertEqual(next(original.iter_attachments()).get_payload(decode=True),b'owned attachment')
        self.assertTrue(r.has_reply(self.db,self.cid,doc['id'],enrol,email['id']))
        self.assertFalse(r.has_reply(self.db,self.cid,doc['id'],enrol,'different-email'))
        self.assertEqual(self.db.single("select count(*) from automation_email_events where cid=%s and event_type='reply'",self.cid),1)
        self.assertTrue(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'requested_gift'))
        self.assertEqual(self.state(enrol)['status'],'ready')
        saved=self.db.single('select data from automation_replies where cid=%s',self.cid)
        self.assertNotIn('text',saved);self.assertNotIn('attachments',saved)
    def test_automatic_replies_are_not_qualifying_or_forwarded(self):
        doc,enrol,email,address=self.route(tags=['requested_gift'])
        cases=[('Auto-Submitted','auto-replied'),('X-Autoreply','yes'),('Precedence','bulk'),('Content-Type','multipart/report; report-type=delivery-status'),('Content-Type','multipart/report; report-type=disposition-notification')]
        with patch.object(m,'smtp_forward') as send:
            for i,(name,value) in enumerate(cases):
                raw=(f'From: {enrol["contact_email"]}\r\nTo: {address}\r\nMessage-ID: <automatic-{i}@example.invalid>\r\nSubject: Automatic\r\n{name}: {value}\r\n\r\n').encode()
                self.assertEqual(m.ingest_headers(self.db,self.cfg,raw,i+1,'1',lambda:self.fail('Automatic reply body should not be fetched')),1)
            send.assert_not_called()
        self.assertFalse(r.has_reply(self.db,self.cid,doc['id'],enrol));self.assertFalse(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'requested_gift'))
    def test_unknown_and_wrong_aliases_never_fetch_or_mutate(self):
        doc,enrol,email,address=self.route()
        with patch.object(m,'smtp_forward') as send:
            for target in (address.replace('replies+','unrelated+'),'replies+edcom-'+'c'*24+'@edcom.example.invalid'):
                raw=self.raw(target,enrol['contact_email'])
                self.assertEqual(m.ingest_headers(self.db,self.cfg,raw,1,'1',lambda:self.fail('Unknown mail body should not be fetched')),0)
            send.assert_not_called()
        self.assertEqual(self.db.single('select count(*) from automation_replies where cid=%s',self.cid),0)
    def test_changed_contact_identity_is_forwarded_without_automation_side_effects(self):
        doc,enrol,email,address=self.route(tags=['requested_gift'])
        self.db.execute(f'update contacts."contacts_{self.cid}" set email=%s where contact_id=%s','changed-'+enrol['contact_email'],enrol['contact_id'])
        with patch.object(m,'smtp_forward',return_value='accepted') as sender:self.inbound(address,enrol['contact_email']);self.assertEqual(sender.call_count,1)
        self.assertFalse(r.has_reply(self.db,self.cid,doc['id'],enrol));self.assertFalse(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'requested_gift'))
    def test_reply_stops_waiting_contact_and_linked_engage_but_not_unrelated_workflow(self):
        excite,enrol,email,address=self.route();engage=self.create();other=self.create()
        current=self.enrol(engage,enrol['contact_email']);unrelated=self.enrol(other,enrol['contact_email'])
        for doc,sources in [(excite,[]),(engage,[excite['id']])]:self.db.automations.patch(doc['id'],{'published':{**doc['published'],'stop_on_reply':True,'reply_stop_sources':sources}})
        self.step(excite,enrol);self.assertEqual(self.state(enrol)['status'],'waiting')
        with patch.object(m,'smtp_forward',return_value='accepted'):self.inbound(address,enrol['contact_email'])
        self.assertEqual(self.state(enrol)['status'],'exited');self.assertEqual(self.state(current)['status'],'exited');self.assertEqual(self.state(unrelated)['status'],'ready')
        self.assertEqual(self.state(enrol)['exit_metadata']['rule_type'],'replied')
    def test_reply_conditions_use_current_enrolment_and_specific_email(self):
        doc,enrol,email,address=self.route()
        with patch.object(m,'smtp_forward',return_value='accepted'):self.inbound(address,enrol['contact_email'])
        condition={'type':'replied_email','automation_email_id':email['id']}
        self.assertTrue(a._evaluate_automation_condition_item(self.db,self.cid,doc['id'],enrol['id'],enrol['contact_id'],condition,0)['result'])
        self.assertFalse(a._evaluate_automation_condition_item(self.db,self.cid,doc['id'],'new-enrolment',enrol['contact_id'],condition,0)['result'])
        self.assertFalse(a._evaluate_automation_condition_item(self.db,self.cid,doc['id'],enrol['id'],enrol['contact_id'],{'type':'not_replied_email'},0)['result'])
    def test_failed_forward_retries_while_uncertain_never_blindly_resends(self):
        doc,enrol,email,address=self.route()
        with patch.object(m,'smtp_forward',return_value='failed'):
            with self.assertRaises(m.mailbox.MailboxError):self.inbound(address,enrol['contact_email'])
        with patch.object(m,'smtp_forward',return_value='uncertain') as send:
            self.inbound(address,enrol['contact_email']);self.inbound(address,enrol['contact_email']);self.assertEqual(send.call_count,1)
        self.assertEqual(self.db.single("select data->>'forward_status' from automation_replies where cid=%s",self.cid),'uncertain')
        self.assertEqual(self.db.single("select count(*) from automation_email_events where cid=%s and event_type='reply'",self.cid),1)
    def test_reply_path_hands_off_then_followup_reply_grants_welcome_once(self):
        welcome = 'received_welcome_sequence'
        wait = {'id':'wait','type':'wait_duration','label':'Wait','duration':{'days':2,'hours':0,'minutes':0}}
        followup = self.create([wait, {'id':'normal','type':'add_tag','label':'Normal reminder','draft_tag':'normal_reminder'},
            self.end(), {'id':'replyDone','type':'add_tag','label':'Nurture done','draft_tag':welcome}, self.end('replyEnd')],reply_node_id='replyDone')
        self.user_patch('/api/automations/'+followup['id'],json={'stop_on_reply':True,'reply_node_id':'replyDone'})
        followup=self.user_post('/api/automations/'+followup['id']+'/publish')
        source = self.create([wait, {'id':'normal','type':'add_tag','label':'Normal reminder','draft_tag':'old_reminder'},
            self.end(), {'id':'handoff','type':'enrol_automation','label':'Follow up','automation_id':followup['id']},self.end('replyEnd')],reply_node_id='handoff')
        self.user_patch('/api/automations/'+source['id'],json={'stop_on_reply':True,'reply_node_id':'handoff'})
        source=self.user_post('/api/automations/'+source['id']+'/publish')
        source,enrol,email,address=self.route(doc=source)
        self.step(source,enrol)
        self.db.execute('update automation_enrolments set data=data||%s where id=%s',
            {'trigger_depth':a._automation_trigger_max_depth()-1,'trigger_correlation_id':'original-signup-root'},enrol['id'])
        with patch.object(m,'smtp_forward',return_value='accepted'):
            self.inbound(address,enrol['contact_email'],{'MessageID':'<nurture@example.invalid>'})
            self.assertEqual(self.state(enrol)['current_node_id'],'handoff')
            self.step(source,enrol);self.step(source,enrol)
            target=a._enrolment_obj(self.db.row('select id,cid,automation_id,contact_id,contact_email,data from automation_enrolments where cid=%s and automation_id=%s',self.cid,followup['id']))
            self.assertEqual(target['trigger_depth'],1)
            self.assertEqual(target['trigger_correlation_id'],'reply:'+self.state(enrol)['reply_path']['reply_id'])
            self.assertFalse(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],welcome))
            self.assertFalse(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'old_reminder'))
            self.step(followup,target)
            _,_,_,second=self.route(doc=followup,enrol=target)
            self.inbound(second,target['contact_email'],{'MessageID':'<followup@example.invalid>'})
            self.assertEqual(self.state(target)['current_node_id'],'replyDone')
            self.step(followup,target);self.step(followup,target)
            self.inbound(second,target['contact_email'],{'MessageID':'<followup@example.invalid>'})
        self.assertEqual(self.state(enrol)['status'],'exited')
        self.assertEqual(self.state(target)['status'],'exited')
        self.assertTrue(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],welcome))
        self.assertFalse(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'normal_reminder'))
        self.assertEqual(self.db.single('select count(*) from automation_enrolments where cid=%s and automation_id=%s',self.cid,followup['id']),1)

    def test_reply_path_is_validated_and_claim_owner_redirects_after_acknowledgement(self):
        from api import automation_exit_rules as exits
        doc=self.create([{'id':'wait','type':'wait_duration','label':'Wait','duration':{'days':2,'hours':0,'minutes':0}},self.end(),
            {'id':'replyDone','type':'add_tag','label':'Done','draft_tag':'received_welcome_sequence'},self.end('replyEnd')],reply_node_id='replyDone')
        self.user_patch('/api/automations/'+doc['id'],json={'stop_on_reply':True,'reply_node_id':'missing'})
        self.assertEqual(self.simulate_post('/api/automations/'+doc['id']+'/publish',headers=self.headers()).status_code,400)
        self.user_patch('/api/automations/'+doc['id'],json={'reply_node_id':'replyDone','draft':doc['draft']})
        doc=self.user_post('/api/automations/'+doc['id']+'/publish')
        doc,enrol,email,address=self.route(doc=doc)
        token=shortuuid.uuid()
        self.db.execute('update automation_enrolments set data=data||%s where id=%s',{'status':'running','running_status':'ready','claim_token':token},enrol['id'])
        with patch.object(m,'smtp_forward',return_value='accepted'):self.inbound(address,enrol['contact_email'])
        self.assertEqual(self.state(enrol)['claim_token'],token)
        self.assertEqual(self.state(enrol)['pending_rule_exit']['reply_node_id'],'replyDone')
        exits.finish_claim(self.db,self.cid,doc['id'],enrol['id'],token,{'status':'ready','current_node_id':'end'})
        self.assertEqual(self.state(enrol)['current_node_id'],'replyDone')
        self.step(doc,enrol);self.step(doc,enrol)
        self.assertTrue(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'received_welcome_sequence'))

    def test_reply_path_preserves_pause_and_never_overrides_unsubscribe(self):
        from api.events import persist_marketing_unsubscribe
        for paused in (True, False):
            doc=self.create([{'id':'wait','type':'wait_duration','label':'Wait','duration':{'days':2,'hours':0,'minutes':0}},self.end(),
                {'id':'done','type':'add_tag','label':'Done','draft_tag':'received_welcome_sequence'},self.end('replyEnd')],reply_node_id='done')
            self.user_patch('/api/automations/'+doc['id'],json={'stop_on_reply':True,'reply_node_id':'done'})
            doc=self.user_post('/api/automations/'+doc['id']+'/publish')
            doc,enrol,email,address=self.route(doc=doc)
            self.step(doc,enrol)
            if paused:self.user_post('/api/automations/'+doc['id']+'/pause')
            with patch.object(m,'smtp_forward',return_value='accepted'):
                self.inbound(address,enrol['contact_email'],{'MessageID':'<pause-'+enrol['id']+'@example.invalid>'})
            self.assertEqual(self.state(enrol)['status'],'paused_ready' if paused else 'ready')
            self.assertFalse(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'received_welcome_sequence'))
            if paused:
                self.user_post('/api/automations/'+doc['id']+'/resume')
                self.step(doc,enrol)
                self.assertTrue(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'received_welcome_sequence'))
            else:
                with self.db.transaction():persist_marketing_unsubscribe(self.db,self.cid,enrol['contact_email'],'owned-test')
                self.assertEqual(self.state(enrol)['status'],'exited')
                self.assertFalse(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'received_welcome_sequence'))

    def test_postmark_is_not_tracked_even_without_reply_connection(self):
        doc=self.create();enrol=self.enrol(doc);self.db.execute('delete from automation_reply_settings where cid=%s',self.cid)
        self.assertEqual(r.route_reply(self.db,self.cid,doc,{'track_replies':True},enrol,{'delivery_service':'postmark'},'run','owner@example.invalid','Owner <owner@example.invalid>'),'owner@example.invalid')
        self.assertEqual(self.db.single('select count(*) from automation_reply_routes where cid=%s',self.cid),0)
    def test_disabling_tracking_keeps_forwarding_old_routes_without_new_actions(self):
        doc,enrol,email,address=self.route(tags=['requested_gift'])
        self.db.execute('update automation_reply_settings set data=data||%s where cid=%s',{'enabled':False},self.cid)
        with patch.object(m,'smtp_forward',return_value='accepted') as send:self.inbound(address,enrol['contact_email']);self.assertEqual(send.call_count,1)
        self.assertFalse(r.has_reply(self.db,self.cid,doc['id'],enrol))
    def test_customer_settings_expose_neither_credentials_nor_global_route_control(self):
        response=self.simulate_post('/api/customer-connections/replies',headers={**self.headers(),c.ACTION_HEADER:'1'},json={'revision':1,'enabled':False}).json
        self.assertFalse(response['enabled']);self.assertEqual(response['revision'],2)
        self.assertNotIn('PRIVATE',json.dumps(response));self.assertNotIn('username',response);self.assertNotIn('imap_host',response)
        self.assertEqual(self.simulate_post('/api/customer-connections/replies',headers={**self.headers(),c.ACTION_HEADER:'1'},json={'revision':1,'enabled':True}).status_code,409)
        self.assertEqual(self.simulate_post('/api/customer-connections/replies',headers={**self.headers(),c.ACTION_HEADER:'1'},json={'revision':2,'enabled':True,'smtp_host':'attacker.invalid'}).status_code,400)
        self.assertIn(self.simulate_get('/api/customer-replies/old-postmark').status_code,(401,404))
    def test_imap_fetch_is_header_only_and_never_marks_mail_read(self):
        client=MagicMock();client.uid.return_value=('OK',[(b'1',b'From: owned@example.invalid\r\n\r\n'),b')'])
        self.assertEqual(m.fetch_headers(client,7),b'From: owned@example.invalid\r\n\r\n')
        self.assertIn('BODY.PEEK[HEADER.FIELDS',client.uid.call_args.args[2]);self.assertEqual(client.uid.call_args.args[:2],('FETCH','7'))
    def test_uid_cursor_does_not_advance_past_a_forward_failure(self):
        doc,enrol,email,address=self.route();raw=self.raw(address,enrol['contact_email'])
        client=MagicMock();client.capabilities=(b'UIDPLUS',)
        @contextmanager
        def connection(*args,**kwargs):yield client
        with patch.object(m.mailbox,'connect',connection),patch.object(m,'secret',return_value='owned'),patch.object(m.mailbox,'uid_validity',return_value='1'),patch.object(m.mailbox,'pending_uids',return_value=[1]),patch.object(m,'fetch_headers',return_value=raw),patch.object(m.mailbox,'fetch_message',return_value=raw),patch.object(m,'smtp_forward',return_value='failed'):
            state=m.collect(self.db)
        self.assertEqual(state['error_code'],'reply_forward_failed')
        self.assertEqual(m.current(self.db,m.CENTRAL)[1]['last_uid'],0)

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
                self.assertIn('+',address);self.assertTrue(address.endswith('@edcom.example.invalid'))
                self.step(doc,enrol) # Begin the real two-day wait.
                if should_reply:
                    with patch.object(m,'smtp_forward',return_value='accepted'):
                        response=self.inbound(address,enrol['contact_email'],{'MessageID':'branch-'+enrol['id']})
                        self.assertEqual(response,1)
                a._run_next_automation_enrolment(self.db,self.cid,doc['id'],enrol['id'],skip_wait=True)
                decision=self.step(doc,enrol)
                self.assertEqual(decision['enrolment']['current_node_id'],'gift' if should_reply else 'joined')
                if should_reply:self.step(doc,enrol)
                self.step(doc,enrol)
                self.assertTrue(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'reply_branch_joined'))
                self.assertEqual(sender.call_count,2 if should_reply else 1)

    def test_permanent_delete_targets_one_uid_and_never_uses_global_expunge(self):
        client=MagicMock();client.capabilities=('UIDPLUS',);client.uid.return_value=('OK',[])
        m.delete_message(client,17)
        self.assertEqual(client.uid.call_args_list[0].args,('STORE','17','+FLAGS.SILENT','(\\Deleted)'))
        self.assertEqual(client.uid.call_args_list[1].args,('EXPUNGE','17'))
        client.expunge.assert_not_called()
        client.capabilities=()
        with self.assertRaises(m.mailbox.MailboxError):m.delete_message(client,18)

    def test_cross_account_route_cannot_change_this_contact(self):
        doc,enrol,email,address=self.route(tags=['requested_gift'])
        self.db.execute('update automation_reply_routes set cid=%s where cid=%s','synthetic-unconfigured-owner',self.cid)
        try:
            with patch.object(m,'smtp_forward') as send:self.assertEqual(self.inbound(address,enrol['contact_email']),0);send.assert_not_called()
            self.assertFalse(r.has_reply(self.db,self.cid,doc['id'],enrol))
        finally:self.db.execute('update automation_reply_routes set cid=%s where cid=%s',self.cid,'synthetic-unconfigured-owner')

    def test_opt_out_wins_over_handoff_tags_and_paused_other_enrolment(self):
        from api.contact_status import statuses
        followup=self.create([{'id':'welcome','type':'add_tag','label':'Welcome','draft_tag':'received_welcome_sequence'},self.end()])
        source=self.create([{'id':'wait','type':'wait_duration','label':'Wait','duration':{'days':2,'hours':0,'minutes':0}},self.end(),
            {'id':'handoff','type':'enrol_automation','label':'Follow up','automation_id':followup['id']},self.end('replyEnd')],reply_node_id='handoff')
        self.user_patch('/api/automations/'+source['id'],json={'stop_on_reply':True,'reply_node_id':'handoff'})
        source=self.user_post('/api/automations/'+source['id']+'/publish')
        source,enrol,email,address=self.route(doc=source,tags=['requested_gift'])
        self.step(source,enrol)
        other=self.create();other_enrol=self.enrol(other,enrol['contact_email']);self.user_post('/api/automations/'+other['id']+'/pause')
        with patch.object(m,'smtp_forward',return_value='accepted') as sender:
            self.inbound(address,enrol['contact_email'],{'TextBody':'Thanks, please unsubscribe me.'})
            self.inbound(address,enrol['contact_email'],{'TextBody':'replay with changed body'})
            sender.assert_not_called()
        self.assertTrue(statuses(self.db,self.cid,[enrol['contact_email']])[enrol['contact_email']]['unsubscribed'])
        self.assertEqual(self.state(enrol)['status'],'exited');self.assertEqual(self.state(other_enrol)['status'],'exited')
        self.assertEqual(self.db.single('select count(*) from automation_enrolments where cid=%s and automation_id=%s',self.cid,followup['id']),0)
        self.assertFalse(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'requested_gift'))
        self.assertFalse(a._contact_has_tag(self.db,self.cid,enrol['contact_id'],'received_welcome_sequence'))
        self.assertFalse(r.has_reply(self.db,self.cid,source['id'],enrol))
        saved=self.db.single('select data from automation_replies where cid=%s',self.cid)
        self.assertEqual(saved['opt_out_status'],'unsubscribed');self.assertEqual(saved['actions_status'],'processed');self.assertNotIn('text',saved)

    def test_unsubscribe_never_forwards_and_negated_reply_stays_subscribed(self):
        from api.contact_status import statuses
        source,enrol,email,address=self.route()
        with patch.object(m,'smtp_forward',side_effect=AssertionError('Opt-outs must never forward')) as forward:
            self.inbound(address,enrol['contact_email'],{'TextBody':'opt-out'})
            forward.assert_not_called()
        self.assertEqual(self.db.single("select data->>'forward_status' from automation_replies where cid=%s",self.cid),'handled_opt_out')
        self.assertTrue(statuses(self.db,self.cid,[enrol['contact_email']])[enrol['contact_email']]['unsubscribed'])
        other,current,email,address=self.route()
        with patch.object(m,'smtp_forward',return_value='accepted'):
            self.inbound(address,current['contact_email'],{'TextBody':"Please don't unsubscribe me"})
        self.assertFalse(statuses(self.db,self.cid,[current['contact_email']])[current['contact_email']]['unsubscribed'])

    def test_account_enabled_captures_by_default_without_activating_reply_actions(self):
        source=self.create();enrol=self.enrol(source)
        address=r.route_reply(self.db,self.cid,source,{'id':'default-email','name':'Default capture'},enrol,
            {'id':'send'},'default-'+enrol['id'],'owner@example.invalid','Owner <owner@example.invalid>')
        self.assertIn('+edcom-',address)
        with patch.object(m,'smtp_forward',return_value='accepted') as forward:
            self.inbound(address,enrol['contact_email'],{'TextBody':'YES'})
            self.assertEqual(forward.call_count,1)
        self.assertEqual(self.state(enrol)['status'],'ready')
        self.db.execute('update automation_reply_settings set data=data||%s where cid=%s',{'enabled':False},self.cid)
        plain=r.route_reply(self.db,self.cid,source,{'id':'disabled-email'},enrol,{'id':'send'},'disabled-'+enrol['id'],
            'owner@example.invalid','Owner <owner@example.invalid>')
        self.assertEqual(plain,'owner@example.invalid')

    def test_broadcast_default_routes_are_idempotent_and_opt_out_never_forwards(self):
        source=self.create();enrol=self.enrol(source)
        # Other suites share this account; a broadcast reply must add no
        # automation email events, irrespective of previously retained events.
        event_count=self.db.single('select count(*) from automation_email_events where cid=%s',self.cid)
        def route():return r.broadcast_reply(self.db,self.cid,'owned-broadcast','owned-send',{'Email':enrol['contact_email']},
            'owner@example.invalid','Owner <owner@example.invalid>')
        address=route();self.assertEqual(route(),address)
        self.assertEqual(self.db.single("select count(*) from automation_reply_routes where cid=%s and automation_id='broadcast:owned-broadcast'",self.cid),1)
        with patch.object(m,'smtp_forward',return_value='accepted') as forward:
            self.inbound(address,enrol['contact_email'],{'TextBody':'Hello','MessageID':'<broadcast-normal@example.invalid>'})
            self.assertEqual(forward.call_count,1)
            self.assertEqual(self.state(enrol)['status'],'ready')
            self.inbound(address,enrol['contact_email'],{'TextBody':'unsubscribe','MessageID':'<broadcast-optout@example.invalid>'})
            self.assertEqual(forward.call_count,1)
        self.assertEqual(self.state(enrol)['status'],'exited')
        self.assertEqual(self.db.single('select count(*) from automation_email_events where cid=%s',self.cid),event_count)

    def test_real_native_campaign_audience_encoder_assigns_distinct_default_reply_routes(self):
        import io,os
        from urllib.parse import urlsplit
        from api import campaigns
        from api.shared.utils import MPDictReader,MPDictWriter
        from api.shared.s3 import s3_write,s3_write_stream,s3_read_stream
        from unittest.mock import Mock
        doc=self.create([{'id':'wait','type':'wait_duration','label':'Wait','duration':{'days':1,'hours':0,'minutes':0}},self.end()])
        enrolments=[self.enrol(doc),self.enrol(doc)];cid=self.cid
        company=self.db.single('select data from companies where id=%s',cid);parent=self.db.single('select cid from routes where id=%s',company['routes'][0])
        sink=shortuuid.uuid();camp=shortuuid.uuid()
        self.db.execute('insert into sinks(id,cid,data) values(%s,%s,%s)',sink,parent,{'name':'Owned native encoder fixture','url':'http://native.fixture.invalid','accesskey':'owned-fake-key','ipdata':[]})
        self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',camp,cid,{'name':'Owned default reply campaign','lists':[],'supplists':[]})
        self.addCleanup(lambda:self.db.execute('delete from native_unsubscribe_keys where sink_id=%s',sink))
        self.addCleanup(lambda:self.db.execute('delete from campaigns where id=%s',camp))
        self.addCleanup(lambda:self.db.execute('delete from sinks where id=%s',sink))
        stream=io.BytesIO();writer=MPDictWriter(stream,['Email','Name','!!edcom_reply_to']);writer.writeheader()
        for index,enrol in enumerate(enrolments):writer.writerow({'Email':enrol['contact_email'],'Name':'Owner '+str(index),'!!edcom_reply_to':'forged@example.invalid'})
        stream.seek(0);key='lists/owned-reply-'+camp+'/audience.blk';body='templates/owned-reply-'+camp
        s3_write_stream(os.environ['s3_databucket'],key,stream);s3_write(os.environ['s3_databucket'],body,b'<p>Owned</p>')
        payload={'policytype':'mta','sinkid':sink,'sendid':'owned-first','from':'{{Name}} <sender@example.invalid>',
            'returnpath':'sender@example.invalid','fromdomain':'example.invalid','replyto':'owner@example.invalid',
            'subject':'Owned','template':body,'listkey':key,'settingsid':sink}
        with patch('api.campaigns.requests.post',return_value=Mock()) as native:
            campaigns.send_queued_camp.run(cid,camp,'owned-first','',payload,0,2,strict=True)
        request=next(call.kwargs['json'] for call in native.call_args_list if call.args[0].endswith('/send-lists'))
        self.assertEqual(request['replyto'],'{{!!edcom_reply_to}}');self.assertEqual(request['from'],payload['from'])
        selected=urlsplit(request['listurls'][0]).path.split('/transfer/',1)[1]
        with s3_read_stream(os.environ['s3_transferbucket'],selected) as content:audience=list(MPDictReader(content))
        self.assertEqual(len(audience),2);self.assertNotEqual(audience[0]['!!edcom_reply_to'],audience[1]['!!edcom_reply_to'])
        for index,row in enumerate(audience):
            self.assertNotEqual(row['!!edcom_reply_to'],'forged@example.invalid')
            token=row['!!edcom_reply_to'].split('+edcom-')[1].split('@')[0]
            route=self.db.single('select data from automation_reply_routes where cid=%s and id=%s',cid,token)
            self.assertEqual(route['message_kind'],'broadcast');self.assertEqual(route['fromaddr'],'Owner '+str(index)+' <sender@example.invalid>')
            self.assertEqual(route['forward_to'],'owner@example.invalid')
