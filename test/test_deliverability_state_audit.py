"""Aggregate historical diagnostics remain read-only and reveal no addresses."""
import importlib.util
import json
from pathlib import Path
import shortuuid
import test_base

spec=importlib.util.spec_from_file_location('state_audit',Path(__file__).resolve().parents[1]/'scripts/audit_deliverability_state.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class DeliverabilityStateAudit(test_base.TestBase):
    def test_finds_inconsistency_without_repairing_or_exposing_recipient(self):
        cid=self.user_cookie['cid'];email='audit-'+shortuuid.uuid().lower()+'@example.invalid'
        lid=self.user_post('/api/lists',json={'name':'read-only historical audit'})['id']
        self.user_post('/api/lists/'+lid+'/feed',json={'email':email})
        before=module.audit(self.db,cid)['profile_block_without_retained']['complained']
        self.db.execute(f'update contacts."contacts_{cid}" set props=props || %s where email=%s',{'Complained':['true']},email)
        report=module.audit(self.db,cid)
        self.assertEqual(report['profile_block_without_retained']['complained'],before+1)
        self.assertNotIn(email,json.dumps(report))
        self.assertIsNone(self.db.single('select true from unsublogs where cid=%s and email=%s',cid,email))
        self.assertEqual(self.db.single(f'select props from contacts."contacts_{cid}" where email=%s',email)['Complained'],['true'])
