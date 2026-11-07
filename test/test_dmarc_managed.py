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
