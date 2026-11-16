import copy
import test_base


class TestAutomationEditorChanges(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.cid = self.user_cookie['cid']
        self.db.set_cid(self.cid)
        self.a = self.user_post('/api/automations', json={'name':'Owned editor state fixture'})
        self.path = '/api/automations/' + self.a['id']
        self.nodes = [{'id':'wait','type':'wait_duration','label':'Wait','duration':{'days':0,'hours':0,'minutes':5}},
                      {'id':'end','type':'exit','label':'Exit'}]
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.db.execute("delete from userlogs where cid=%s and data->>'link_id'=%s",self.cid,self.a['id'])
        self.db.execute('delete from automations where cid=%s and id=%s',self.cid,self.a['id'])

    def get(self):
        return self.user_get(self.path)

    def publish(self):
        self.user_patch(self.path,json={'entry':{'type':'manual'},'reentry':'once','draft':{'nodes':self.nodes}})
        self.user_post(self.path+'/publish')

    def test_empty_new_draft_has_nothing_to_publish_then_nodes_enable_it(self):
        self.assertFalse(self.get()['publication_pending'])
        self.user_patch(self.path,json={'draft':{'nodes':self.nodes}})
        self.assertTrue(self.get()['publication_pending'])
        self.assertNotIn('publication_pending',self.db.automations.get(self.a['id']))

    def test_publication_edit_save_revert_and_republication(self):
        self.publish();self.assertFalse(self.get()['publication_pending'])
        changed=copy.deepcopy(self.nodes);changed[0]['duration']['minutes']=10
        result=self.user_patch(self.path,json={'draft':{'nodes':changed}})
        self.assertTrue(result['publication_pending']);self.assertTrue(self.get()['publication_pending'])
        result=self.user_patch(self.path,json={'draft':{'nodes':self.nodes}})
        self.assertFalse(result['publication_pending'])
        self.user_patch(self.path,json={'draft':{'nodes':changed}});self.user_post(self.path+'/publish')
        self.assertFalse(self.get()['publication_pending'])

    def test_name_pause_and_runtime_metadata_do_not_require_republication(self):
        self.publish();result=self.user_patch(self.path,json={'name':'Renamed fixture'})
        self.assertFalse(result['publication_pending'])
        self.user_post(self.path+'/pause');self.assertFalse(self.get()['publication_pending'])

    def test_entry_reentry_exit_and_reply_changes_are_unpublished(self):
        self.publish()
        for field,value,original in [('entry',{'type':'tag_added','tag':'fixture'},{'type':'manual'}),
                                     ('reentry','multiple','once'),
                                     ('exit_rules',[{'type':'has_tag','tags':['fixture']}],[]),
                                     ('stop_on_reply',True,False)]:
            with self.subTest(field=field):
                self.assertTrue(self.user_patch(self.path,json={field:value})['publication_pending'])
                self.assertFalse(self.user_patch(self.path,json={field:original})['publication_pending'])

    def test_email_only_draft_revision_enables_publication(self):
        self.publish()
        self.db.automations.patch(self.a['id'],{'email_drafts_enabled':True,'email_draft_revision':1})
        self.assertTrue(self.get()['publication_pending'])
        self.user_post(self.path+'/publish');self.assertFalse(self.get()['publication_pending'])
        self.db.automations.patch(self.a['id'],{'email_draft_revision':2})
        self.assertTrue(self.get()['publication_pending'])

    def test_invalid_saved_draft_remains_loadable_and_reviewable(self):
        self.publish();self.user_patch(self.path,json={'draft':{'nodes':[]}})
        self.assertTrue(self.get()['publication_pending'])

    def test_response_flag_is_not_persisted_and_ownership_checks_still_apply(self):
        self.publish();self.get()
        self.assertNotIn('publication_pending',self.db.automations.get(self.a['id']))
        result=self.simulate_get(self.path,headers={'X-Auth-UID':self.admin_cookie['uid'],'X-Auth-Cookie':self.admin_cookie['id']})
        self.assertIn(result.status_code,(401,403))
