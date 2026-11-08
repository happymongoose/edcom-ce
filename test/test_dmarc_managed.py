"""Managed reception uses verified database ownership, never message headers."""
import json,tempfile
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
import falcon
import test_base
import test_dmarc_reporting as fixture
from test_dmarc_parser import xml,mail
from api import dmarc_managed as g,dmarc_reporting as m,dmarc_spool as s

class TestManagedDmarc(test_base.TestBase):
    clear=fixture.TestDmarcReporting.clear
    headers=fixture.TestDmarcReporting.headers
    config=fixture.TestDmarcReporting.config
    def setUp(self):
        super().setUp();self.owner=self.user_cookie['cid'];self.other=self.admin_cookie['cid']
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'spool.sqlite'
        self.cfg={'format':1,'reporting_domain':'reports.example.test','ready':True}
        config_patch=patch.object(g,'configuration',return_value=self.cfg);config_patch.start();self.addCleanup(config_patch.stop)
        path_patch=patch.object(g,'SPOOL',self.path);path_patch.start();self.addCleanup(path_patch.stop)
        key=Path(self.temp.name)/'key';key.write_bytes(Fernet.generate_key());key.chmod(0o600)
        key_patch=patch.dict('os.environ',{'DMARC_MAILBOX_KEY_FILE':str(key)});key_patch.start();self.addCleanup(key_patch.stop)
        self.clear();self.addCleanup(self.clear)
    def save(self,domains=None,confirm=False):
        return g.save(self.db,self.owner,'fixture',{'domains':domains or ['example.test'],'enabled':True,'confirm_switch':confirm})
    def verify(self,name='example.test'):
        self.db.execute("update dmarc_domains set verified_at=now(),proof='fixture' where owner_cid=%s and domain=%s",self.owner,name)
    def alias(self,name='example.test'):
        return self.db.single('select managed_alias from dmarc_domains where owner_cid=%s and domain=%s',self.owner,name)

    def test_allocations_wait_for_verification_and_derive_exact_domain_dns(self):
        view=self.save();alias=self.alias()
        self.assertRegex(alias,r'^r-[a-f0-9]{48}@reports.example.test$')
        self.assertFalse(view['mailbox']['password_configured'])
        self.assertEqual(view['mailbox']['mode'],'managed')
        self.assertEqual(view['domains'][0]['report_uri'],'mailto:'+alias)
        self.assertIsNone(view['domains'][0]['external_authorization'])
        self.assertEqual(g.routes(self.db),[])
        g.collect(self.db);self.assertFalse(s.known(self.path,alias))
        self.verify();g.collect(self.db);self.assertTrue(s.known(self.path,alias))

    def test_two_domain_aliases_cannot_import_each_others_reports(self):
        view=self.save(['example.test','other.example.test'])
        self.assertEqual([x['domain'] for x in view['domains']],['example.test','other.example.test'])
        self.assertEqual(len({x['report_uri'] for x in view['domains']}),2)
        self.assertFalse(view['collector_stale'])
        self.verify();self.verify('other.example.test');g.collect(self.db)
        first=self.alias();second=self.alias('other.example.test')
        self.assertNotEqual(first,second)
        s.accept(self.path,second,mail(xml()))
        g.collect(self.db)
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),0)
        self.assertEqual(s.metrics(self.path)['quarantine']['messages'],1)
        s.accept(self.path,first,mail(xml()));g.collect(self.db)
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),1)
        self.assertFalse(s.pending(self.path))
        # Exact replay is idempotent, including a collector restart.
        s.accept(self.path,first,mail(xml()));g.collect(self.db)
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),1)

    def test_disconnect_revokes_map_and_queued_mail_without_losing_history(self):
        self.save();self.verify();g.collect(self.db);alias=self.alias()
        s.accept(self.path,alias,mail(xml()))
        m.disconnect(self.db,self.owner,'fixture')
        g.collect(self.db)
        self.assertFalse(s.known(self.path,alias))
        self.assertEqual(s.metrics(self.path)['quarantine']['messages'],1)
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),0)

    def test_switching_from_imap_needs_explicit_confirmation_and_removes_secret(self):
        m.save(self.db,self.owner,'fixture',self.config())
        with self.assertRaises(falcon.HTTPConflict):self.save()
        self.assertIsNotNone(m.current(self.db,self.owner)[3])
        self.save(confirm=True)
        self.assertIsNone(m.current(self.db,self.owner)[3])
        self.assertEqual(m.current(self.db,self.owner)[2]['mode'],'managed')

    def test_http_action_owner_scope_and_readiness(self):
        payload={'domains':['example.test'],'enabled':True,'confirm_switch':False}
        denied=self.simulate_put('/api/dmarc-reporting/managed',headers=self.headers(action=False),json=payload)
        self.assertEqual(denied.status_code,403)
        good=self.simulate_put('/api/dmarc-reporting/managed',headers=self.headers(),json=payload)
        self.assertEqual(good.status_code,200,good.text)
        other=self.simulate_get('/api/dmarc-reporting',headers=self.headers(self.admin_cookie))
        self.assertFalse(other.json['configured'])
        self.cfg['ready']=False
        unavailable=self.simulate_put('/api/dmarc-reporting/managed',headers=self.headers(),json=payload)
        self.assertEqual(unavailable.status_code,503)

    def test_receipt_history_is_bounded_without_deleting_saved_history(self):
        self.save();self.verify();g.collect(self.db);alias=self.alias()
        with patch.object(m,'MAX_MAIL_RECEIPTS',1):
            s.accept(self.path,alias,mail(xml()));g.collect(self.db)
            s.accept(self.path,alias,mail(xml()));g.collect(self.db)
            self.assertEqual(self.db.single('select count(*) from dmarc_mail_receipts where owner_cid=%s',self.owner),1)
            self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),1)
            self.assertTrue(m.overview(self.db,self.owner)['receipt_capacity_reached'])
            self.assertEqual(s.metrics(self.path)['quarantine']['messages'],1)

    def test_live_database_remains_authority_when_spool_map_is_forged(self):
        self.save();self.verify();g.collect(self.db)
        unknown='r-'+'f'*48+'@reports.example.test'
        s.synchronize(self.path,[unknown]);s.accept(self.path,unknown,mail(xml()))
        g.collect(self.db)
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),0)
        self.assertEqual(s.metrics(self.path)['quarantine']['messages'],1)

    def prepare(self):
        return g.save(self.db,self.owner,'fixture',{'domains':['example.test'],'enabled':True,'confirm_switch':False,'prepare_only':True})

    def test_overlap_preserves_password_identity_and_separate_imap_cursor(self):
        m.save(self.db,self.owner,'fixture',self.config())
        self.verify()
        row=m.current(self.db,self.owner)
        raw=mail(xml())
        m.ingest(self.db,self.owner,row[0],row[1],'imap-validity',81,raw)
        before=m.current(self.db,self.owner)
        view=self.prepare()
        after=m.current(self.db,self.owner)
        self.assertEqual(after[0],before[0])
        self.assertEqual(after[3],before[3])
        self.assertEqual(after[2]['state'],before[2]['state'])
        self.assertEqual(view['mailbox'].get('mode') or 'imap','imap')
        self.assertTrue(view['mailbox']['password_configured'])
        self.assertEqual(view['domains'][0]['report_uri'],'mailto:'+before[2]['report_address'])
        self.assertEqual(view['domains'][0]['managed_report_uri'],'mailto:'+self.alias())
        g.collect(self.db)
        s.accept(self.path,self.alias(),raw)
        g.collect(self.db)
        final=m.current(self.db,self.owner)
        self.assertEqual(final[2]['state']['last_uid'],81)
        self.assertEqual(final[2]['state']['uidvalidity'],'imap-validity')
        self.assertEqual(final[2]['managed_state']['last_counts']['duplicate'],1)
        self.assertTrue(final[2]['managed_state']['uidvalidity'].startswith('managed-'))
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),1)

    def test_overlap_cancel_revokes_new_address_and_keeps_old_connection(self):
        m.save(self.db,self.owner,'fixture',self.config())
        self.verify();self.prepare();g.collect(self.db)
        alias=self.alias();s.accept(self.path,alias,mail(xml()))
        before=m.current(self.db,self.owner)
        g.cancel_handover(self.db,self.owner,'fixture');g.collect(self.db)
        after=m.current(self.db,self.owner)
        self.assertEqual(after[0],before[0])
        self.assertEqual(after[3],before[3])
        self.assertEqual(after[2]['state'],before[2]['state'])
        self.assertNotIn('handover',after[2])
        self.assertFalse(s.known(self.path,alias))
        self.assertEqual(s.metrics(self.path)['quarantine']['messages'],1)

    def test_overlap_completion_requires_dns_and_matching_managed_report(self):
        m.save(self.db,self.owner,'fixture',self.config())
        self.verify();self.prepare();g.collect(self.db)
        alias=self.alias()
        with patch.object(m,'txt_values',return_value=['v=DMARC1; p=reject; rua=mailto:old@example.test']):
            with self.assertRaises(falcon.HTTPConflict):g.complete_handover(self.db,self.owner,'fixture')
        def dns(name):
            return ['v=DMARC1; p=reject; rua=mailto:'+alias] if name=='_dmarc.example.test' else ['v=DMARC1']
        with patch.object(m,'txt_values',side_effect=dns):
            with self.assertRaises(falcon.HTTPConflict):g.complete_handover(self.db,self.owner,'fixture')
            s.accept(self.path,alias,mail(xml()));g.collect(self.db)
            view=g.complete_handover(self.db,self.owner,'fixture')
        self.assertEqual(view['mailbox']['mode'],'managed')
        self.assertFalse(view['mailbox']['password_configured'])
        self.assertEqual(view['domains'][0]['report_uri'],'mailto:'+alias)
        self.assertIsNone(m.current(self.db,self.owner)[3])

    def test_overlap_rejects_changed_domains_and_disabled_connection(self):
        m.save(self.db,self.owner,'fixture',self.config())
        with self.assertRaises(falcon.HTTPConflict):
            g.save(self.db,self.owner,'fixture',{'domains':['other.example.test'],'enabled':True,'confirm_switch':False,'prepare_only':True})
        m.disconnect(self.db,self.owner,'fixture')
        with self.assertRaises(falcon.HTTPConflict):self.prepare()

    def test_scheduled_managed_parsing_waits_but_revocation_remains_prompt(self):
        self.save();self.verify();g.collect(self.db,scheduled=True)
        alias=self.alias()
        s.accept(self.path,alias,mail(xml()))
        g.collect(self.db,scheduled=True)
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),0)
        self.assertEqual(s.metrics(self.path)['pending']['messages'],1)
        m.request_collection(self.db,self.owner,'fixture');g.collect(self.db,scheduled=True)
        self.assertEqual(self.db.single('select count(*) from dmarc_reports where owner_cid=%s',self.owner),1)
        s.accept(self.path,alias,mail(xml()))
        m.disconnect(self.db,self.owner,'fixture');g.collect(self.db,scheduled=True)
        self.assertFalse(s.known(self.path,alias))
        self.assertEqual(s.metrics(self.path)['quarantine']['messages'],1)

    def test_handover_finish_race_and_cross_customer_actions_keep_password(self):
        m.save(self.db,self.owner,'fixture',self.config())
        self.verify();self.prepare();g.collect(self.db)
        alias=self.alias();s.accept(self.path,alias,mail(xml()));g.collect(self.db)
        before=m.current(self.db,self.owner)
        changed=[False]
        def dns(name):
            if not changed[0]:
                changed[0]=True
                m.save(self.db,self.owner,'fixture',self.config(password='',label='Changed during verification'))
            return ['v=DMARC1; p=reject; rua=mailto:'+alias] if name=='_dmarc.example.test' else ['v=DMARC1']
        with patch.object(m,'txt_values',side_effect=dns):
            with self.assertRaises(falcon.HTTPConflict):g.complete_handover(self.db,self.owner,'fixture')
        self.assertEqual(m.current(self.db,self.owner)[3],before[3])
        for action,doc in [('cancel-handover',{}),('complete-handover',{'confirm_stop_imap':True})]:
            own_missing_header=self.simulate_post('/api/dmarc-reporting/actions/'+action,headers=self.headers(action=False),json=doc)
            self.assertEqual(own_missing_header.status_code,403)
            other=self.simulate_post('/api/dmarc-reporting/actions/'+action,headers=self.headers(self.admin_cookie),json=doc)
            self.assertEqual(other.status_code,409)
        self.assertEqual(m.current(self.db,self.owner)[3],before[3])

    def test_managed_backlog_uses_bounded_faster_catchup(self):
        self.save();self.verify();g.collect(self.db,scheduled=True)
        alias=self.alias()
        for n in range(51):s.accept(self.path,alias,mail(xml()))
        m.request_collection(self.db,self.owner,'fixture');g.collect(self.db,scheduled=True)
        row=m.current(self.db,self.owner)
        self.assertEqual(row[2]['state']['pending_messages'],1)
        self.assertEqual(row[2]['state']['status'],'catching_up')
        delay=m.datetime.fromisoformat(row[2]['next_due_at'])-m.now()
        self.assertGreater(delay,m.timedelta(minutes=4))
        self.assertLessEqual(delay,m.timedelta(minutes=5))
        g.collect(self.db,scheduled=True)
        self.assertEqual(s.metrics(self.path)['pending']['messages'],1)
        g.collect(self.db)
        self.assertEqual(m.current(self.db,self.owner)[2]['state']['pending_messages'],0)


    def test_overlap_review_counts_only_managed_messages_and_keeps_legacy_receipts(self):
        m.save(self.db,self.owner,'fixture',self.config())
        self.verify();self.prepare()
        identity,revision,_,_=m.current(self.db,self.owner)
        ordinary=b'Subject: Ordinary owned inbox message\r\n\r\nNot a DMARC report'
        m.ingest(self.db,self.owner,identity,revision,'123',1,ordinary)
        m.ingest(self.db,self.owner,identity,revision,'123',2,
                 mail(xml().replace(b'<domain>example.test</domain>',b'<domain>other.example.test</domain>')))
        g.collect(self.db);s.accept(self.path,self.alias(),ordinary);g.collect(self.db)
        self.assertEqual(m.overview(self.db,self.owner)['managed_review_messages'],1)
        self.db.execute('insert into dmarc_mail_receipts(owner_cid,mailbox_id,uidvalidity,uid,data) values(%s,%s,%s,%s,%s)',
                        self.owner,identity,'managed-legacy',90,{'status':'unrecognised','counts':{}})
        self.assertEqual(m.overview(self.db,self.owner)['managed_review_messages'],2)
        self.assertEqual(self.db.single('select count(*) from dmarc_mail_receipts where owner_cid=%s',self.owner),4)
        self.assertIsNotNone(m.current(self.db,self.owner)[3])
