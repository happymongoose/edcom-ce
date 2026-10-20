"""Admin-only backup notices never expose provider credentials or customer data."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import falcon
from api.backup_health import BackupHealth, health


class BackupHealthTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'health.json';self.now=datetime.now(timezone.utc)
    def record(self,**extra):
        doc={'format':1,'environment':'production','last_verified_at':self.now.isoformat(),
            'last_attempt_status':'verified','schedule_enabled':True,'secret':'must never leak'}
        doc.update(extra);self.path.write_text(json.dumps(doc))
    def test_missing_or_nonproduction_does_not_claim_scheduled_protection(self):
        self.assertEqual(health(self.path),{'configured':False})
        self.record(environment='dev');self.assertEqual(health(self.path),{'configured':False})
    def test_failure_overdue_and_disabled_are_visible_and_sanitised(self):
        cases=[({'last_attempt_status':'failed'},'danger'),
            ({'last_verified_at':(self.now-timedelta(hours=37)).isoformat()},'warning'),
            ({'schedule_enabled':False},'warning')]
        for extra,level in cases:
            self.record(**extra);result=health(self.path,self.now)
            self.assertEqual(result['level'],level);self.assertNotIn('secret',json.dumps(result))
    def test_malformed_future_and_symlink_records_warn_without_leaking(self):
        self.path.write_text('secret invalid json');self.assertEqual(health(self.path)['level'],'warning')
        self.record(last_verified_at=(self.now+timedelta(days=1)).isoformat())
        self.assertEqual(health(self.path,self.now)['level'],'warning')
        self.path.unlink();self.path.symlink_to('/etc/passwd')
        self.assertEqual(health(self.path)['level'],'warning')
    def test_current_success_and_no_cache_admin_response(self):
        self.record();self.assertEqual(health(self.path,self.now)['level'],'success')
        req=SimpleNamespace(context={'admin':True,'impersonating':False,'api':False});resp=Mock()
        with patch('api.backup_health.health',return_value={'configured':False}):BackupHealth().on_get(req,resp)
        resp.set_header.assert_called_once_with('Cache-Control','no-store')
    def test_customer_impersonation_and_api_key_cannot_read_status(self):
        for context in ({},{'admin':False},{'admin':True,'impersonating':True},{'admin':True,'api':True}):
            with patch('api.backup_health.health') as read:
                with self.assertRaises(falcon.HTTPForbidden):BackupHealth().on_get(SimpleNamespace(context=context),Mock())
                read.assert_not_called()


if __name__=='__main__':unittest.main()
