"""Account isolation and truthful recipient-level diagnostic message logs."""
from datetime import datetime
import uuid
import csv
import io
import os
import zipfile
import shortuuid
from api import message_logs
import test_base


class TestMessageLogs(test_base.TestBase):
    def setUp(self):
        super().setUp();self.cid=self.user_cookie['cid'];self.db.set_cid(self.cid)
        self.ids=[];self.emails=[]
        self.list=self.user_post('/api/lists',json={'name':'Owned message log fixture'})['id']
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for table,key in [('native_feedback_batches','batch_id'),('native_unsubscribe_keys','sink_id'),('sinks','id'),('message_log_snapshots','send_id'),('delivery_admissions','send_id'),
                          ('camplogs','campid'),('automation_email_events','send_step_run_id'),
                          ('automation_step_runs','id'),('automation_enrolments','automation_id'),
                          ('automations','id'),('messages','id'),('funnels','id'),('campaigns','id')]:
            self.db.execute('delete from '+table+' where '+key+'=any(%s)',self.ids)
        for email in self.emails:
            from api.shared import contacts
            contacts.erase(self.db,self.cid,[email],unsublog=False)
        self.db.execute('delete from lists where id=%s',self.list)

    def ident(self):
        ident=shortuuid.uuid();self.ids.append(ident);return ident

    def contact(self):
        email='log-'+uuid.uuid4().hex+'@example.invalid';self.emails.append(email)
        self.user_post('/api/lists/'+self.list+'/feed',json={'email':email})
        contact=self.db.single(f'select contact_id from contacts."contacts_{self.cid}" where email=%s',email)
        return email,contact

    def source(self,kind='broadcast',cid=None):
        ident=self.ident();table='campaigns' if kind=='broadcast' else 'messages'
        data={'name':'Owned '+kind,'subject':'Current subject','fromname':'Owned sender','returnpath':'sender@example.invalid'}
        if kind=='funnel':
            parent=self.ident();self.db.execute('insert into funnels(id,cid,data) values(%s,%s,%s)',parent,cid or self.cid,{'name':'Owned sequence'})
            data['funnel']=parent
        self.db.execute('insert into '+table+'(id,cid,data) values(%s,%s,%s)',ident,cid or self.cid,data)
        return ident

    def admission(self,source,email,status='sent',delivery='owned-batch',sink='owned-sink'):
        self.db.execute('''insert into delivery_admissions(sink_id,attempt_id,cid,send_id,delivery_id,email,status)
            values(%s,%s,%s,%s,%s,%s,%s)''',sink,uuid.uuid4().hex,self.cid,source,delivery,email,status)

    def get(self,kind,**params):
        result=self.simulate_get('/api/message-logs/'+kind,params=params,headers={
            'X-Auth-UID':self.user_cookie['uid'],'X-Auth-Cookie':self.user_cookie['id']})
        self.assertEqual(result.status_code,200,result.text);return result.json

    def test_broadcast_exact_subject_and_recipient_delivery(self):
        source=self.source();email,_=self.contact();self.admission(source,email)
        message_logs.snapshot(self.db,self.cid,source,'owned-batch','Actual subject B','Owned sender <sender@example.invalid>')
        message_logs.snapshot(self.db,self.cid,source,'owned-batch','Overwrite attempt','other@example.invalid')
        result=self.get('broadcast',search='Actual subject B')
        self.assertEqual(result['total'],1);row=result['records'][0]
        self.assertEqual(row['subject'],'Actual subject B');self.assertEqual(row['summary_status'],'Accepted by recipient server')
        self.assertFalse(row['open']);self.assertFalse(row['click']);self.assertNotIn('history_note',row)
        self.assertEqual(self.get('broadcast',search='no match')['total'],0)
        self.assertEqual(self.get('broadcast',source='foreign-source')['total'],0)

    def test_legacy_contact_send_without_timestamp_is_explicit(self):
        source=self.source('funnel');email,contact=self.contact()
        self.db.execute(f'insert into contacts."contact_send_logs_{self.cid}"(contact_id,campid) values(%s,%s)',contact,source)
        result=self.get('funnel',search=email);row=result['records'][0]
        self.assertEqual(row['summary_status'],'Historical send recorded');self.assertIsNone(row['ts'])
        self.assertIn('incomplete',row['history_note']);self.assertIn('Owned sequence',row['source_name'])
        self.assertEqual(self.get('funnel',search=email,start='2026-01-01T00:00:00Z')['total'],0)

    def automation(self,status='failed',provider='edcom'):
        aid=self.ident();eid=self.ident();rid=self.ident();email,contact=self.contact()
        self.db.execute('insert into automations(id,cid,data) values(%s,%s,%s)',aid,self.cid,{'name':'Owned automation'})
        self.db.execute('''insert into automation_enrolments(id,cid,automation_id,contact_id,contact_email,data)
            values(%s,%s,%s,%s,%s,'{}')''',eid,self.cid,aid,contact,email)
        data={'created':'2026-12-08T10:00:00Z','subject':'Automation subject','status':status,'automation_email_id':'fixture',
              'recipient_email':email,'delivery_provider':provider,'error':'Review held step','failure_status':'held' if status=='failed' else None}
        if status=='succeeded':data['sent']=True
        self.db.execute('''insert into automation_step_runs(id,cid,automation_id,enrolment_id,contact_id,node_id,node_type,data)
            values(%s,%s,%s,%s,%s,'send','send_email',%s)''',rid,self.cid,aid,eid,contact,data)
        return aid,eid,rid,email,contact

    def test_failed_before_smtp_and_postmark_submission_are_visible(self):
        a,e,r,email,c=self.automation()
        row=self.get('automation',search=email)['records'][0]
        self.assertEqual(row['summary_status'],'Held');self.assertEqual(row['status'],'Review held step')
        a,e,r,email,c=self.automation('succeeded','postmark')
        row=self.get('automation',search=email)['records'][0]
        self.assertEqual(row['summary_status'],'Submitted');self.assertEqual(row['provider'],'Postmark')

    def test_automation_click_matches_exact_send_and_implies_open(self):
        a,e,r,email,c=self.automation('succeeded');self.admission(r,email)
        self.db.execute('''insert into automation_email_events(id,cid,contact_id,contact_email,automation_id,
            automation_email_id,enrolment_id,send_node_id,send_step_run_id,event_type,ts,data)
            values(%s,%s,%s,%s,%s,'fixture',%s,'send',%s,'click',now(),'{}')''',self.ident(),self.cid,c,email,a,e,r)
        self.db.execute('''insert into automation_email_events(id,cid,contact_id,contact_email,automation_id,
            automation_email_id,enrolment_id,send_node_id,send_step_run_id,event_type,ts,data)
            values(%s,%s,%s,%s,%s,'other-email',%s,'send',%s,'open',now(),'{}')''',self.ident(),self.cid,c,email,self.ident(),e,r)
        row=self.get('automation',search=email)['records'][0]
        self.assertTrue(row['display_open']);self.assertTrue(row['click']);self.assertEqual(row['summary_status'],'Clicked')
        self.assertFalse(row['open'])

    def test_account_isolation_pagination_validation_and_read_only(self):
        own=self.source();foreign=self.source(cid=self.admin_cookie['cid'])
        for _ in range(12):
            email,_=self.contact();self.admission(own,email);self.admission(foreign,email)
        first=self.get('broadcast');second=self.get('broadcast',page=2)
        self.assertEqual(first['total'],12);self.assertEqual(len(second['records']),2)
        self.assertFalse({r['id'] for r in first['records']} & {r['id'] for r in second['records']})
        before=self.db.single('select count(*) from delivery_admissions where send_id=any(%s)',self.ids)
        self.get('broadcast');self.assertEqual(before,self.db.single('select count(*) from delivery_admissions where send_id=any(%s)',self.ids))
        self.assertEqual(self.simulate_get('/api/message-logs/broadcast').status_code,401)
        self.assertEqual(self.simulate_get('/api/message-logs/broadcast',headers={
            'X-Auth-UID':self.admin_cookie['uid'],'X-Auth-Cookie':self.admin_cookie['id']}).status_code,401)
        headers={'X-Auth-UID':self.user_cookie['uid'],'X-Auth-Cookie':self.user_cookie['id']}
        for params in ({'page':'bad'},{'page':'-1'},{'start':'bad'},{'start':'2026-12-09','end':'2026-01-01'}):
            self.assertEqual(self.simulate_get('/api/message-logs/broadcast',params=params,headers=headers).status_code,400)
        self.assertEqual(self.simulate_get('/api/message-logs/unknown',headers=headers).status_code,404)

    def test_native_hourly_engagement_uses_the_exact_receipt_time(self):
        a,e,r,email,c=self.automation('succeeded');self.admission(r,email)
        self.db.execute('''insert into automation_email_events(id,cid,contact_id,contact_email,automation_id,
            automation_email_id,enrolment_id,send_node_id,send_step_run_id,event_type,ts,data)
            values(%s,%s,%s,%s,%s,'fixture',%s,'send',%s,'click','2026-12-08 10:00:00',%s)''',
            self.ident(),self.cid,c,email,a,e,r,{'created':'2026-12-08T10:57:23Z'})
        row=self.get('automation',search=email)['records'][0]
        click=next(h for h in row['history'] if h['event']=='Click recorded')
        self.assertEqual(click['ts'],'2026-12-08T10:57:23+00:00')
        self.assertIn('grouped by hour',click['status'])
        self.assertTrue(row['click']);self.assertTrue(row['display_open'])

    def test_missing_native_receipt_is_explicit_without_fabricating_time(self):
        a,e,r,email,c=self.automation('succeeded')
        self.db.execute('''insert into automation_email_events(id,cid,contact_id,contact_email,automation_id,
            automation_email_id,enrolment_id,send_node_id,send_step_run_id,event_type,ts,data)
            values(%s,%s,%s,%s,%s,'fixture',%s,'send',%s,'open','2026-12-08 10:00:00',%s)''',
            self.ident(),self.cid,c,email,a,e,r,{'created':'malformed'})
        row=self.get('automation',search=email)['records'][0]
        event=next(h for h in row['history'] if h['event']=='Open')
        self.assertEqual(event['ts'],'2026-12-08T10:00:00+00:00')
        self.assertIn('exact event time was not recorded',event['status'])

    def feedback(self,send,event,sink='owned-sink',status='applied'):
        ident=uuid.uuid4().hex;self.ids.append(ident)
        self.db.execute('''insert into native_feedback_batches(sink_id,batch_id,payload_hash,payload,status,updated_at)
            values(%s,%s,%s,%s,%s,'2026-12-08 11:32:17+00')''',sink,ident,'fixture',
            {'events':[dict(event,c=send)],'statevents':[]},status)

    def test_native_uid_only_unsubscribe_uses_owned_applied_receipt(self):
        from api.shared.send import encrypt
        for kind in ('automation','broadcast','funnel'):
            with self.subTest(kind=kind):
                if kind=='automation':_,_,source,email,_=self.automation('succeeded')
                else:source=self.source(kind);email,_=self.contact()
                self.admission(source,email)
                token=encrypt(email)
                self.feedback(source,{'t':'unsub','u':token,'ts':123456})
                row=self.get(kind,search=email)['records'][0]
                self.assertTrue(row['unsub']);self.assertEqual(row['summary_status'],'Unsubscribed')
                event=next(h for h in row['history'] if h['event']=='Unsubscribed')
                self.assertEqual(event['ts'],'2026-12-08T11:32:17+00:00')
                self.assertEqual(event['status'],'Time recorded by EDCOM.')
                self.assertNotIn('123456',str(row));self.assertNotIn(token,str(row))

    def test_native_token_recipient_sink_and_applied_state_are_required(self):
        from api.shared.send import encrypt
        _,_,source,email,_=self.automation('succeeded');self.admission(source,email)
        self.feedback(source,{'t':'unsub','u':encrypt('other@example.invalid')})
        self.feedback(source,{'t':'unsub','u':'invalid-token'})
        self.feedback(source,{'t':'unsub','e':email,'u':encrypt('other@example.invalid')})
        self.feedback(source,{'t':'unsub','u':encrypt(email)},sink='foreign-sink')
        self.feedback(source,{'t':'unsub','u':encrypt(email)},status='pending')
        row=self.get('automation',search=email)['records'][0]
        self.assertFalse(row['unsub']);self.assertEqual(row['summary_status'],'Accepted by recipient server')

    def signed_token(self,sink,send,email):
        import hmac,hashlib
        from api.shared.send import encrypt
        from api.shared.native_tokens import signing_key
        uid=encrypt(email);key=signing_key(self.db,sink)
        signature=hmac.new(bytes.fromhex(key),(send+':'+sink+':'+uid).encode(),hashlib.sha256).hexdigest()
        return 'v1.'+sink+'.'+uid+'.'+signature

    def owned_sink(self):
        sink=self.db.sinks.add({'type':'mta_sink','name':'Owned signed-token log sink'})
        self.ids.append(sink);return sink

    def test_signed_native_receipt_matches_the_real_sender_protocol(self):
        sink=self.owned_sink()
        self.db.execute('update sinks set cid=(select cid from companies where id=%s) where id=%s',self.cid,sink)
        for kind in ('automation','broadcast','funnel'):
            with self.subTest(kind=kind):
                if kind=='automation':_,_,source,email,_=self.automation('succeeded')
                else:source=self.source(kind);email,_=self.contact()
                self.admission(source,email,sink=sink)
                token=self.signed_token(sink,source,email)
                self.feedback(source,{'t':'unsub','u':token},sink=sink)
                row=self.get(kind,search=email)['records'][0]
                self.assertTrue(row['unsub']);self.assertEqual(row['summary_status'],'Unsubscribed')
                self.assertNotIn(token,str(row))

    def test_signed_receipt_requires_signature_send_and_exact_admission_sink(self):
        sink=self.owned_sink();other=self.owned_sink()
        _,_,source,email,_=self.automation('succeeded');self.admission(source,email,sink=sink)
        token=self.signed_token(sink,source,email)
        self.feedback(source,{'t':'unsub','u':token[:-1]+('a' if token[-1]!='a' else 'b')},sink=sink)
        self.feedback(source,{'t':'unsub','u':self.signed_token(sink,'other-send',email)},sink=sink)
        self.feedback(source,{'t':'unsub','u':self.signed_token(other,source,email)},sink=sink)
        row=self.get('automation',search=email)['records'][0]
        self.assertFalse(row['unsub']);self.assertEqual(row['summary_status'],'Accepted by recipient server')

    def test_automation_id_collision_cannot_misattributed_to_broadcast(self):
        a,e,r,email,c=self.automation('succeeded');self.admission(r,email)
        self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',r,self.cid,{'name':'Collision'})
        self.assertEqual(self.get('broadcast',search=email)['total'],0)
        self.assertEqual(self.get('automation',search=email)['total'],1)

    def test_http_export_preserves_filters_and_produces_readable_csv(self):
        source=self.source();email,_=self.contact();self.admission(source,email)
        other,_=self.contact();self.admission(source,other)
        headers={'X-Auth-UID':self.user_cookie['uid'],'X-Auth-Cookie':self.user_cookie['id']}
        response=self.simulate_post('/api/message-logs/broadcast/export',params={'search':email},headers=headers)
        self.assertEqual(response.status_code,200,response.text)
        ident=response.json['id']
        try:
            row=self.db.single('select data from exports where id=%s and cid=%s',ident,self.cid)
            self.assertTrue(row['complete'],row);self.assertEqual(row['count'],1)
            from api.shared.s3 import s3_read
            path=row['url'].split('/transfer/',1)[1]
            with zipfile.ZipFile(io.BytesIO(s3_read(os.environ['s3_transferbucket'],path))) as archive:
                rows=list(csv.DictReader(io.StringIO(archive.read('broadcast-log.csv').decode())))
            self.assertEqual(rows[0]['To'],email)
            self.assertEqual(rows[0]['Status'],'Accepted by recipient server')
        finally:self.db.execute('delete from exports where id=%s',ident)

    def test_foreign_broadcast_id_collision_cannot_leak_into_owned_funnel_history(self):
        source=self.source('funnel')
        self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',source,self.admin_cookie['cid'],{'name':'Foreign broadcast'})
        self.db.execute("insert into camplogs(campid,email,cmd,ts) values(%s,'foreign@example.invalid','open',now())",source)
        self.assertEqual(self.get('funnel')['total'],0)

    def test_held_subject_test_attempt_keeps_its_actual_assignment(self):
        a,e,r,email,c=self.automation()
        self.db.execute('update automation_step_runs set data=data||%s where id=%s',
            {'subject_assignment':{'subject':'Assigned subject B'}},r)
        result=self.get('automation',search='Assigned subject B')
        self.assertEqual(result['total'],1);self.assertEqual(result['records'][0]['subject'],'Assigned subject B')
