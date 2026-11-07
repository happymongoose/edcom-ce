import json,secrets,tempfile
from pathlib import Path
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from cryptography.fernet import Fernet
import test_base
from api import dmarc_reporting as m
from api import dmarc_mailbox as transport
from api.shared.db import open_db
from test_dmarc_parser import xml,mail

class TestDmarcReporting(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.owner=self.user_cookie['cid'];self.other=self.admin_cookie['cid']
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        key=Path(self.temp.name)/'key';key.write_bytes(Fernet.generate_key());key.chmod(0o600)
        self.environment=patch.dict('os.environ',{'DMARC_MAILBOX_KEY_FILE':str(key)});self.environment.start();self.addCleanup(self.environment.stop)
        self.clear();self.addCleanup(self.clear)
    def clear(self):
        for table in ['dmarc_reports','dmarc_mail_receipts','dmarc_domains','dmarc_mailboxes','dmarc_reporting_audit']:
            self.db.execute('delete from '+table+' where owner_cid=any(%s)',[self.owner,self.other])
    def headers(self,cookie=None,action=True,**extra):
        cookie=cookie or self.user_cookie
        result={'X-Auth-UID':cookie['uid'],'X-Auth-Cookie':cookie['id'],**extra}
        if action:result['X-DMARC-Action']='1'
        return result
    def config(self,**extra):
        return {'label':'Owned reports','report_address':'dmarc@example.test','imap_host':'mail.example.test','imap_port':993,
                'username':'dmarc@example.test','password':'owned-mailbox-secret','domains':['example.test'],'enabled':True,**extra}
    def save(self,owner=None,**extra):return m.save(self.db,owner or self.owner,'fixture-actor',self.config(**extra))
    def verified(self,owner=None,name='example.test'):
        owner=owner or self.owner
        self.db.execute("update dmarc_domains set verified_at=now(),proof='owned-fixture' where owner_cid=%s and domain=%s",owner,name)
    def row(self):return m.current(self.db,self.owner)
    def ingest(self,raw=None,uid=1,owner=None):
        owner=owner or self.owner;r=m.current(self.db,owner)
        return m.ingest(self.db,owner,r[0],r[1],'123',uid,raw if raw is not None else mail(xml()))

    def test_customer_settings_encrypted_and_private_http_path(self):
        with patch('api.app.log.debug') as log:
            response=self.simulate_put('/api/dmarc-reporting',headers=self.headers(),json=self.config())
        self.assertEqual(response.status_code,200)
        self.assertNotIn('owned-mailbox-secret',response.text)
        self.assertNotIn('owned-mailbox-secret',repr(log.call_args_list))
        self.assertTrue(response.json['mailbox']['password_configured'])
        row=self.row();self.assertNotIn('owned-mailbox-secret',row[3]);self.assertNotIn('password',row[2])
        self.assertEqual(transport.unseal(self.owner,row[0],row[3]),'owned-mailbox-secret')
        audit=list(self.db.execute('select data from dmarc_reporting_audit where owner_cid=%s',self.owner))
        self.assertNotIn('owned-mailbox-secret',repr(audit))
    def test_missing_action_header_api_key_and_owner_overrides_rejected(self):
        self.assertEqual(self.simulate_put('/api/dmarc-reporting',headers=self.headers(action=False),json=self.config()).status_code,403)
        self.assertEqual(self.simulate_put('/api/dmarc-reporting',headers=self.headers(),json=self.config(owner_cid=self.other)).status_code,400)
        user=self.db.users.get(self.user_cookie['uid']);key=secrets.token_hex(24);old=user.get('apikey')
        self.db.users.patch(user['id'],{'apikey':key})
        try:self.assertEqual(self.simulate_get('/api/dmarc-reporting',headers={'X-Auth-APIKey':key}).status_code,403)
        finally:self.db.users.patch(user['id'],{'apikey':old})
        self.assertEqual(self.simulate_get('/api/dmarc-reporting?owner='+self.other,headers=self.headers()).status_code,400)
    def test_other_customer_cannot_read_configuration_or_report_detail(self):
        self.save();self.verified();self.ingest()
        other=self.simulate_get('/api/dmarc-reporting',headers=self.headers(self.admin_cookie))
        self.assertEqual(other.status_code,200);self.assertFalse(other.json['configured'])
        key=self.db.single('select report_key from dmarc_reports where owner_cid=%s',self.owner)
        self.assertEqual(self.simulate_get('/api/dmarc-reporting/reports/'+key,headers=self.headers(self.admin_cookie)).status_code,404)
        own=self.simulate_get('/api/dmarc-reporting/reports/'+key,headers=self.headers())
        self.assertEqual(own.status_code,200);self.assertEqual(own.json['total'],5)
    def test_valid_customer_impersonation_stays_with_the_selected_customer(self):
        self.save()
        response=self.simulate_get('/api/dmarc-reporting',headers=self.headers(self.admin_cookie,**{'X-Auth-Impersonate':self.owner}))
        self.assertEqual(response.status_code,200);self.assertTrue(response.json['configured'])
        self.assertNotIn('owned-mailbox-secret',response.text)
    def test_domain_proof_is_customer_scoped_and_cannot_be_claimed_twice(self):
        self.save();self.save(self.other)
        a=self.db.single('select challenge from dmarc_domains where owner_cid=%s',self.owner)
        b=self.db.single('select challenge from dmarc_domains where owner_cid=%s',self.other)
        with patch.object(m,'txt_values',return_value=['edcom-dmarc-verification='+a]):
            m.verify(self.db,self.owner,'example.test','fixture')
            with self.assertRaises(m.falcon.HTTPConflict):m.verify(self.db,self.other,'example.test','fixture')
        with patch.object(m,'txt_values',return_value=['edcom-dmarc-verification='+b]):
            with self.assertRaises(m.falcon.HTTPConflict):m.verify(self.db,self.other,'example.test','fixture')
    def test_settings_validation_fails_closed(self):
        for extra in [{'report_address':'bad address'},{'imap_host':'localhost'},{'imap_port':143},{'enabled':'false'},
                      {'domains':['example.test','example.test']},{'domains':['example.test',12]},
                      {'password':'secret\r\nINJECT'},{'username':'user\x00name'},{'report_address':'x@example.test\n'}]:
            with self.subTest(extra=list(extra)):
                with self.assertRaises(m.falcon.HTTPBadRequest):self.save(**extra)
    def test_password_keep_requires_same_connection_and_disconnect_removes_secret(self):
        self.save();before=self.row()[3]
        self.save(password='')
        self.assertEqual(self.row()[3],before)
        with self.assertRaises(m.falcon.HTTPBadRequest):self.save(password='',imap_host='other.example.test')
        m.disconnect(self.db,self.owner,'fixture')
        self.assertIsNone(self.row()[3]);self.assertFalse(self.row()[2]['enabled'])
        with self.assertRaises(m.falcon.HTTPBadRequest):self.save(password='')
    def test_missing_encryption_key_does_not_store_plaintext(self):
        with patch.dict('os.environ',{'DMARC_MAILBOX_KEY_FILE':self.temp.name+'/missing'}):
            with self.assertRaises(m.falcon.HTTPServiceUnavailable):self.save()
        self.assertIsNone(self.row())
    def test_multi_domain_mailbox_filters_unverified_and_unrelated_reports(self):
        self.save(domains=['example.test','second.test']);self.verified(name='example.test')
        first=self.ingest()
        self.assertEqual(first['counts']['imported'],1)
        foreign=mail(xml().replace(b'example.test',b'second.test'))
        blocked=self.ingest(foreign,2);self.assertEqual(blocked['counts']['outside_scope'],1)
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),1)
        self.verified(name='second.test')
        self.assertEqual(self.ingest(foreign,3)['counts']['imported'],1)
    def test_duplicate_retries_and_changed_payload_do_not_double_count_or_overwrite(self):
        self.save();self.verified()
        self.assertEqual(self.ingest()['counts']['imported'],1)
        self.assertEqual(self.ingest(uid=2)['counts']['duplicate'],1)
        changed=mail(xml().replace(b'<count>3</count>',b'<count>4</count>'))
        self.assertEqual(self.ingest(changed,3)['counts']['conflict'],1)
        report=self.db.single('select data from dmarc_reports where owner_cid=%s',self.owner)
        self.assertEqual(report['total'],5)
        view=m.overview(self.db,self.owner);self.assertEqual(view['unresolved_conflicts'],1)
        self.assertNotIn('rows',view['reports'][0])
    def test_parallel_message_receipts_apply_exactly_once(self):
        self.save();self.verified();r=self.row()
        def run(uid):
            with open_db() as db:return m.ingest(db,self.owner,r[0],r[1],'123',uid,mail(xml()))
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,[10,11]))
        self.assertEqual(sum(x['counts']['imported'] for x in results),1)
        self.assertEqual(sum(x['counts']['duplicate'] for x in results),1)
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),1)
    def test_collect_skips_junk_and_oversized_message_then_imports_valid_report(self):
        self.save();self.verified()
        with patch.object(transport,'connect',return_value=nullcontext(object())),patch.object(transport,'uid_validity',return_value='123'),patch.object(transport,'pending_uids',return_value=[1,2,3]),patch.object(transport,'fetch_message',side_effect=[transport.MailboxError('message_size'),b'Unrelated message',mail(xml())]):
            result=m.collect(self.db,self.owner)
        self.assertEqual(result['status'],'connected');self.assertEqual(result['last_uid'],3)
        self.assertEqual(result['last_counts']['unrecognised'],2);self.assertEqual(result['last_counts']['imported'],1)
        self.assertEqual(self.db.single('select count(*) from dmarc_mail_receipts where owner_cid=%s',self.owner),3)
    def test_settings_revocation_between_fetch_and_commit_blocks_ingestion(self):
        self.save();self.verified();old=self.row()
        m.disconnect(self.db,self.owner,'fixture')
        self.assertIsNone(m.ingest(self.db,self.owner,old[0],old[1],'123',1,mail(xml())))
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),0)
    def test_unverified_domain_does_not_connect_and_manual_check_is_rate_limited(self):
        self.save()
        with patch.object(transport,'connect') as connection:
            self.assertEqual(m.collect(self.db,self.owner)['status'],'domain_verification_required')
        connection.assert_not_called()
        self.assertTrue(m.request_collection(self.db,self.owner,'fixture')['queued'])
        with self.assertRaises(m.falcon.HTTPTooManyRequests):m.request_collection(self.db,self.owner,'fixture')
    def test_removed_domain_loses_automatic_verification_when_reenabled(self):
        self.save(domains=['example.test','second.test']);self.verified()
        self.save(domains=['second.test'])
        self.save(domains=['example.test','second.test'])
        self.assertIsNone(self.db.single('select verified_at from dmarc_domains where owner_cid=%s and domain=%s',self.owner,'example.test'))

    def test_atomic_receipt_failure_rolls_back_report_and_cursor(self):
        self.save();self.verified();before=self.row()[2]
        execute=self.db.execute
        def fail_receipt(query,*args,**kwargs):
            if 'insert into dmarc_mail_receipts' in query:raise RuntimeError('owned injected failure')
            return execute(query,*args,**kwargs)
        with patch.object(self.db,'execute',side_effect=fail_receipt):
            with self.assertRaises(RuntimeError):self.ingest()
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),0)
        self.assertEqual(self.row()[2],before)
        self.assertEqual(self.ingest()['counts']['imported'],1)

    def test_uidvalidity_reset_reprocesses_without_double_count(self):
        self.save();self.verified();self.ingest(uid=50)
        with patch.object(transport,'connect',return_value=nullcontext(object())),patch.object(transport,'uid_validity',return_value='456'),patch.object(transport,'pending_uids',return_value=[1]) as pending,patch.object(transport,'fetch_message',return_value=mail(xml())):
            result=m.collect(self.db,self.owner)
        self.assertEqual(pending.call_args[0][1],0)
        self.assertEqual(result['uidvalidity'],'456')
        self.assertEqual(result['last_uid'],1)
        self.assertEqual(result['last_counts']['duplicate'],1)
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),1)

    def test_mid_batch_connection_failure_keeps_committed_progress_and_retries_remaining(self):
        self.save();self.verified()
        with patch.object(transport,'connect',return_value=nullcontext(object())),patch.object(transport,'uid_validity',return_value='123'),patch.object(transport,'pending_uids',return_value=[1,2]),patch.object(transport,'fetch_message',side_effect=[mail(xml()),transport.MailboxError('mail_connection_failed')]):
            result=m.collect(self.db,self.owner)
        self.assertEqual(result['status'],'error')
        self.assertEqual(self.row()[2]['state']['last_uid'],1)
        with patch.object(transport,'connect',return_value=nullcontext(object())),patch.object(transport,'uid_validity',return_value='123'),patch.object(transport,'pending_uids',return_value=[2]) as pending,patch.object(transport,'fetch_message',return_value=mail(xml())):
            result=m.collect(self.db,self.owner)
        self.assertEqual(pending.call_args[0][1],1)
        self.assertEqual(result['status'],'connected')
        self.assertEqual(result['last_counts']['duplicate'],1)

    def test_missing_schema_returns_explicit_unavailable_instead_of_server_error(self):
        with patch.object(m,'installed',return_value=False):
            self.assertEqual(self.simulate_get('/api/dmarc-reporting',headers=self.headers()).json,{'installed':False})
            self.assertEqual(self.simulate_post('/api/dmarc-reporting/actions/collect',headers=self.headers(),json={}).status_code,503)
            self.assertEqual(self.simulate_get('/api/dmarc-reporting/reports/'+'a'*64,headers=self.headers()).status_code,503)

    def test_new_domain_verification_revokes_an_inflight_cursor_snapshot(self):
        self.save();old=self.row()
        challenge=self.db.single('select challenge from dmarc_domains where owner_cid=%s',self.owner)
        with patch.object(m,'txt_values',return_value=['edcom-dmarc-verification='+challenge]):
            m.verify(self.db,self.owner,'example.test','fixture')
        self.assertGreater(self.row()[1],old[1])
        self.assertIsNone(m.ingest(self.db,self.owner,old[0],old[1],'123',20,mail(xml())))
        self.assertEqual(self.row()[2]['state']['last_uid'],0)

    def test_empty_new_mailbox_records_uidvalidity_without_inventing_reports(self):
        self.save();self.verified()
        with patch.object(transport,'connect',return_value=nullcontext(object())),patch.object(transport,'uid_validity',return_value='789'),patch.object(transport,'pending_uids',return_value=[]):
            result=m.collect(self.db,self.owner)
        self.assertEqual(result['uidvalidity'],'789')
        self.assertEqual(result['last_uid'],0)
        self.assertEqual(result['last_counts']['imported'],0)
        self.assertFalse(m.overview(self.db,self.owner)['reports'])

    def test_storage_count_quota_preserves_old_reports_and_retains_mail_receipt(self):
        self.save();self.verified();self.ingest()
        changed=mail(xml().replace(b'fixture-1',b'fixture-2'))
        with patch.object(m,'MAX_STORED_REPORTS',1):
            self.assertEqual(self.ingest(uid=2)['counts']['duplicate'],1)
            blocked=self.ingest(changed,3)
        self.assertEqual(blocked['status'],'quota_exceeded')
        self.assertEqual(blocked['counts']['quota_exceeded'],1)
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),1)
        self.assertEqual(m.overview(self.db,self.owner)['quota_messages'],1)
        self.assertEqual(self.row()[2]['state']['last_uid'],3)

    def test_storage_byte_quota_never_inserts_an_over_budget_report(self):
        self.save();self.verified()
        with patch.object(m,'MAX_STORED_BYTES',1):
            blocked=self.ingest()
        self.assertEqual(blocked['status'],'quota_exceeded')
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),0)

    def test_pause_reconnect_and_stalled_scheduler_never_look_connected(self):
        self.save()
        self.assertEqual(self.row()[2]['state']['status'],'queued')
        self.save(enabled=False,password='')
        self.assertEqual(self.row()[2]['state']['status'],'paused')
        self.assertFalse(m.overview(self.db,self.owner)['collector_stale'])
        self.save(enabled=True,password='')
        self.assertEqual(self.row()[2]['state']['status'],'queued')
        data=self.row()[2];data['next_due_at']=m.stamp(m.now()-m.timedelta(hours=1))
        self.db.execute('update dmarc_mailboxes set data=%s where owner_cid=%s',data,self.owner)
        self.assertTrue(m.overview(self.db,self.owner)['collector_stale'])

    def test_customer_deletion_removes_mailbox_secret_domains_reports_and_receipts(self):
        owner='DmarcDeletion'+secrets.token_hex(8)
        def cleanup():
            for table in ['dmarc_reports','dmarc_mail_receipts','dmarc_domains','dmarc_mailboxes','dmarc_reporting_audit']:
                self.db.execute('delete from '+table+' where owner_cid=%s',owner)
            self.db.execute('delete from companies where id=%s',owner)
        self.addCleanup(cleanup)
        self.db.execute('insert into companies(id,cid,data) values(%s,%s,%s)',owner,self.other,{'name':'Owned disposable deletion fixture'})
        self.save(owner);self.verified(owner);self.ingest(owner=owner)
        self.db.execute('delete from companies where id=%s',owner)
        self.assertIsNone(m.current(self.db,owner))
        for table in ['dmarc_domains','dmarc_reports','dmarc_mail_receipts']:
            self.assertEqual(self.db.single('select count(*) from '+table+' where owner_cid=%s',owner),0)
        self.assertEqual(m.collect(self.db,owner)['status'],'disabled')

    def test_replacing_mailbox_identity_keeps_old_uid_receipts_separate(self):
        self.save();self.verified();old=self.row();self.ingest()
        self.save(imap_host='replacement.example.test')
        new=self.row();self.assertNotEqual(old[0],new[0])
        self.assertEqual(transport.unseal(self.owner,new[0],new[3]),'owned-mailbox-secret')
        self.assertEqual(self.ingest()['counts']['duplicate'],1)
        self.assertEqual(self.db.single('select count(*) from dmarc_mail_receipts where owner_cid=%s',self.owner),2)

    def test_polling_intervals_default_and_strict_validation(self):
        self.assertEqual(self.save()['mailbox']['collection_interval_minutes'],120)
        for value in (60,120,240,360):
            self.assertEqual(self.save(collection_interval_minutes=value)['mailbox']['collection_interval_minutes'],value)
        for value in (True,False,"120",120.0,0,5,720,None,[],{}):
            with self.subTest(value=value):
                with self.assertRaises(m.falcon.HTTPBadRequest):self.save(collection_interval_minutes=value)

    def test_normal_poll_backoff_recovery_and_cursor_retention(self):
        self.save();self.verified()
        fixed=m.now()
        with patch.object(m,'now',return_value=fixed), patch.object(transport,'connect',return_value=nullcontext(object())), patch.object(transport,'uid_validity',return_value='valid'), patch.object(transport,'pending_uids',return_value=[]):
            result=m.collect(self.db,self.owner)
        due=m.datetime.fromisoformat(self.row()[2]['next_due_at'])
        self.assertGreaterEqual((due-fixed).total_seconds(),120*60)
        self.assertLessEqual((due-fixed).total_seconds(),122*60)
        self.assertEqual(result['consecutive_errors'],0)
        for number,minutes in enumerate((15,30,60,120,120),1):
            with patch.object(m,'now',return_value=fixed), patch.object(transport,'connect',side_effect=transport.MailboxError('connection')):
                result=m.collect(self.db,self.owner)
            self.assertEqual(result['consecutive_errors'],number)
            self.assertEqual(result['uidvalidity'],'valid')
            delay=(m.datetime.fromisoformat(self.row()[2]['next_due_at'])-fixed).total_seconds()
            self.assertGreaterEqual(delay,minutes*60)
            self.assertLessEqual(delay,(minutes+2)*60)
        with patch.object(transport,'connect',return_value=nullcontext(object())), patch.object(transport,'uid_validity',return_value='valid'), patch.object(transport,'pending_uids',return_value=[]):
            result=m.collect(self.db,self.owner)
        self.assertEqual(result['consecutive_errors'],0)
        self.assertIsNone(result['error_code'])

    def test_unexpected_collector_failure_preserves_committed_cursor(self):
        self.save();self.verified()
        def fail(db,owner):
            self.ingest(uid=99)
            raise RuntimeError('isolated fixture failure')
        with patch.object(m,'open_db',return_value=nullcontext(self.db)),patch.object(m,'collect',side_effect=fail):
            m.tick()
        row=self.row()
        self.assertEqual(row[2]['state']['last_uid'],99)
        self.assertEqual(row[2]['state']['error_code'],'collector_failed')
        self.assertGreater(m.datetime.fromisoformat(row[2]['next_due_at']),m.now()+m.timedelta(minutes=14))

    def test_late_collector_failure_does_not_overwrite_reconfigured_mailbox(self):
        self.save();self.verified()
        def change_and_fail(db,owner):
            self.save(imap_host='new.example.test')
            raise RuntimeError('isolated fixture failure')
        with patch.object(m,'open_db',return_value=nullcontext(self.db)),patch.object(m,'collect',side_effect=change_and_fail):
            m.tick()
        row=self.row()
        self.assertEqual(row[2]['imap_host'],'new.example.test')
        self.assertEqual(row[2]['state']['status'],'queued')
        self.assertNotEqual(row[2]['state'].get('error_code'),'collector_failed')
