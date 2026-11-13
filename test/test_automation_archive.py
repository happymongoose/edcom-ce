"""Archive lifecycle against owned contacts in the disposable API database."""
import unittest
from api import automations
import test_automation_pause as pause_fixture

class TestAutomationArchive(unittest.TestCase):
    def setUp(self):
        self.f=pause_fixture.TestAutomationPause();self.f.setUp()
    def tearDown(self):
        self.f.tearDown()
    def post(self,aid,action):
        return self.f.simulate_post('/api/automations/'+aid+'/'+action,headers=self.f.headers())
    def draft(self):
        a=self.f.user_post('/api/automations',json={'name':'Owned archive draft'})
        self.f.created_automation_ids.append(a['id']);return a
    def test_draft_archive_filter_restore_and_clone_are_account_scoped(self):
        a=self.draft();aid=a['id']
        first=self.post(aid,'archive');self.assertEqual(first.status_code,200,first.text)
        self.assertTrue(first.json['archived']);self.assertEqual(first.json['status'],'draft')
        self.assertEqual(self.post(aid,'archive').json['archived_at'],first.json['archived_at'])
        self.assertNotIn(aid,[item['id'] for item in self.f.user_get('/api/automations')])
        archived=self.f.user_get('/api/automations?archived=true');self.assertIn(aid,[item['id'] for item in archived]);self.assertTrue(next(x for x in archived if x['id']==aid)['can_delete'])
        self.assertIn(aid,[item['id'] for item in self.f.user_get('/api/automations?archived=all')])
        copy=self.post(aid,'duplicate');self.assertEqual(copy.status_code,201,copy.text);self.f.created_automation_ids.append(copy.json['id']);self.assertFalse(copy.json.get('archived',False))
        restored=self.post(aid,'restore');self.assertEqual(restored.status_code,200,restored.text);self.assertFalse(restored.json['archived']);self.assertEqual(restored.json['status'],'draft')
        self.assertEqual(self.post(aid,'restore').json['restored_at'],restored.json['restored_at'])
    def test_archive_freezes_wait_preserves_history_and_restore_does_not_resume(self):
        email=self.f.create_contact();a=self.f.create_automation(nodes=self.f.wait_nodes());aid=a['id'];enrol=self.f.enrol(aid,email)
        waiting=self.f.run_next(aid,enrol['id']);self.assertEqual(waiting.status_code,200,waiting.text)
        before=self.f.history(aid)
        archived=self.post(aid,'archive');self.assertEqual(archived.status_code,200,archived.text);self.assertEqual(archived.json['status'],'paused')
        paused=self.f.list_enrolments(aid)[0];self.assertEqual(paused['status'],'paused_waiting');self.assertIsNone(paused['wake_at']);self.assertGreater(paused['wait']['remaining_seconds'],0)
        self.assertEqual(self.post(aid,'resume').status_code,409)
        self.assertEqual(self.post(aid,'publish').status_code,409)
        changed=self.f.simulate_patch('/api/automations/'+aid,json={'name':'Blocked edit'},headers=self.f.headers());self.assertEqual(changed.status_code,409)
        self.assertNotEqual(self.f.run_next(aid,enrol['id']).status_code,200)
        self.assertGreaterEqual(len(self.f.history(aid)['events']),len(before['events']))
        restored=self.post(aid,'restore');self.assertEqual(restored.json['status'],'paused');self.assertEqual(self.f.list_enrolments(aid)[0]['status'],'paused_waiting')
        self.assertEqual(self.post(aid,'resume').status_code,200)
        self.assertEqual(self.f.list_enrolments(aid)[0]['status'],'waiting')
    def test_archived_published_automation_rejects_manual_and_internal_admissions(self):
        email=self.f.create_contact();a=self.f.create_automation();aid=a['id'];self.assertEqual(self.post(aid,'archive').status_code,200)
        result=self.f.simulate_post('/api/automations/'+aid+'/enrolments',json={'email':email},headers=self.f.headers());self.assertEqual(result.status_code,409,result.text)
        cid=self.f.user_cookie['cid'];self.f.db.set_cid(cid);contact=self.f.db.single('select contact_id from contacts."contacts_'+cid+'" where email=%s',email)
        stale=dict(self.f.db.automations.get(aid));stale['archived']=False
        outcome=automations._create_enrolment_for_contact(self.f.db,cid,aid,stale,contact,email,'trigger')
        self.assertEqual(outcome['reason'],'automation_archived');self.assertEqual(self.f.list_enrolments(aid),[])
        bulk=automations._bulk_enrol_list_bucket(self.f.db,cid,aid,self.f.created_list_ids[0],0,1)
        self.assertEqual(bulk['enrolled_count'],0);self.assertEqual(bulk['error_count'],0);self.assertEqual(bulk['skipped_count'],1);self.assertEqual(bulk['skipped'][0]['reason'],'automation_archived')
    def test_history_blocks_hard_delete_even_if_cached_count_is_zero(self):
        email=self.f.create_contact();a=self.f.create_automation();aid=a['id'];self.f.enrol(aid,email);self.f.db.set_cid(self.f.user_cookie['cid'])
        # Isolated malformed metadata must not defeat authoritative history checks.
        self.f.db.execute("update automations set data=data-'published'-'published_at' || %s where id=%s",{'enrolled_count':0,'status':'draft'},aid)
        listed=next(item for item in self.f.user_get('/api/automations') if item['id']==aid);self.assertFalse(listed['can_delete'])
        result=self.f.simulate_delete('/api/automations/'+aid,headers=self.f.headers());self.assertEqual(result.status_code,400,result.text)
        self.assertEqual(self.post(aid,'archive').status_code,200)
    def test_archive_restore_and_filter_deny_other_accounts_and_malformed_filters(self):
        a=self.draft();self.f.db.execute('update automations set cid=%s where id=%s','other-account-cid',a['id'])
        try:
            self.assertEqual(self.post(a['id'],'archive').status_code,403);self.assertEqual(self.post(a['id'],'restore').status_code,403)
        finally:self.f.db.execute('update automations set cid=%s where id=%s',self.f.user_cookie['cid'],a['id'])
        r=self.f.simulate_get('/api/automations?archived=unexpected',headers=self.f.headers());self.assertEqual(r.status_code,400)

    def test_list_reports_current_contacts_including_waiting_and_paused(self):
        email=self.f.create_contact(); a=self.f.create_automation(nodes=self.f.wait_nodes()); aid=a['id']
        def count():
            return next(x for x in self.f.user_get('/api/automations') if x['id']==aid)['active_enrolled_count']
        self.assertEqual(count(),0)
        enrol=self.f.enrol(aid,email); self.assertEqual(count(),1)
        self.f.run_next(aid,enrol['id']); self.assertEqual(count(),1)
        self.assertEqual(self.f.pause(aid).status_code,200); self.assertEqual(count(),1)
        self.assertEqual(self.f.resume(aid).status_code,200)
        self.f.db.execute("update automation_enrolments set data=data || %s where id=%s", {'status':'completed'},enrol['id'])
        self.assertEqual(count(),0)
        self.f.db.execute("update automation_enrolments set data=data || %s, cid=%s where id=%s", {'status':'ready'},'other-account-cid',enrol['id'])
        try: self.assertEqual(count(),0)
        finally: self.f.db.execute('update automation_enrolments set cid=%s where id=%s',self.f.user_cookie['cid'],enrol['id'])
        self.assertEqual(count(),1)

    def test_removing_automatic_entry_keeps_existing_waiting_contact(self):
        email=self.f.create_contact(); a=self.f.create_automation(nodes=self.f.wait_nodes()); aid=a['id']
        self.f.user_patch('/api/automations/'+aid,json={'entry':{'type':'tag_added','tag':'owned-entry-test'}})
        self.assertEqual(self.post(aid,'publish').status_code,200)
        enrol=self.f.enrol(aid,email); self.f.run_next(aid,enrol['id'])
        before=self.f.list_enrolments(aid)[0]
        self.f.user_patch('/api/automations/'+aid,json={'entry':{'type':'manual'}})
        published=self.post(aid,'publish'); self.assertEqual(published.status_code,200,published.text)
        self.assertEqual(published.json['published']['entry'],{'type':'manual'})
        after=self.f.list_enrolments(aid)[0]
        self.assertEqual(after['status'],'waiting'); self.assertEqual(after['id'],before['id'])
        self.assertEqual(after['wake_at'],before['wake_at'])
        self.assertEqual(published.json['status'],'published')
