import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from test_base import TestBase
from api.shared.edit_revision import revision


class TestEditRevision(TestBase):
    def setUp(self):
        super().setUp()
        self.ident='ui-revision-'+uuid.uuid4().hex
        self.path='/api/broadcasts/'+self.ident
        self.headers={'X-Auth-UID':self.user_cookie['uid'],'X-Auth-Cookie':self.user_cookie['id']}
        self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',self.ident,self.user_cookie['cid'],
                        {'name':'Original','subject':'Original subject','type':'raw','rawText':'<p>Keep content &amp; tokens {{!!unsublink}}</p>',
                         'parts':[],'modified':'2026-11-09T00:00:00Z'})
        self.addCleanup(lambda:self.db.execute('delete from campaigns where id=%s',self.ident))

    def token(self):
        result=self.simulate_get(self.path,headers=self.headers)
        self.assertEqual(result.status_code,200,result.text)
        return result.headers['etag']

    def test_stale_writer_is_rejected_and_unsaved_content_is_not_applied(self):
        token=self.token();headers={**self.headers,'If-Match':token}
        first=self.simulate_patch(self.path,json={'name':'First writer'},headers=headers)
        self.assertEqual(first.status_code,200,first.text)
        self.assertNotEqual(first.headers['etag'],token)
        stale=self.simulate_patch(self.path,json={'name':'Stale overwrite','rawText':'lost'},headers=headers)
        self.assertEqual(stale.status_code,412,stale.text)
        self.assertIn('not been saved',stale.json['description'])
        stored=self.db.single('select data from campaigns where id=%s',self.ident)
        self.assertEqual(stored['name'],'First writer');self.assertIn('Keep content',stored['rawText'])
        self.assertEqual(self.token(),first.headers['etag'])

    def test_two_simultaneous_conditional_writers_have_exactly_one_winner(self):
        token=self.token()
        def write(name):
            return self.simulate_patch(self.path,json={'name':name},headers={**self.headers,'If-Match':token}).status_code
        with ThreadPoolExecutor(max_workers=2) as executor:
            results=list(executor.map(write,['A','B']))
        self.assertEqual(sorted(results),[200,412])
        self.assertIn(self.db.single("select data->>'name' from campaigns where id=%s",self.ident),['A','B'])

    def test_legacy_caller_remains_compatible_and_new_revision_can_be_saved_again(self):
        self.assertEqual(self.simulate_patch(self.path,json={'name':'Legacy'},headers=self.headers).status_code,200)
        for name in ['Conditional first','Conditional second']:
            result=self.simulate_patch(self.path,json={'name':name},headers={**self.headers,'If-Match':self.token()})
            self.assertEqual(result.status_code,200,result.text)

    def test_foreign_or_unimpersonated_admin_cannot_use_conditional_writes(self):
        token=self.token()
        headers={'X-Auth-UID':self.admin_cookie['uid'],'X-Auth-Cookie':self.admin_cookie['id'],'If-Match':token}
        result=self.simulate_patch(self.path,json={'name':'Forbidden'},headers=headers)
        self.assertEqual(result.status_code,403,result.text)
        self.assertEqual(self.db.single("select data->>'name' from campaigns where id=%s",self.ident),'Original')

    def test_derived_delivery_counts_do_not_conflict_with_content_edits(self):
        original={'subject':'Same','rawText':'body','delivered':0,'linkurls':[]}
        changed={**original,'delivered':10,'linkurls':['https://example.invalid']}
        self.assertEqual(revision(original),revision(changed))
        self.assertNotEqual(revision(original),revision({**original,'rawText':'new body'}))

    def test_studio_protocol_requires_revision_and_preserves_legacy_record(self):
        path='/api/studio/broadcasts/'+self.ident
        token=self.simulate_get(path,headers=self.headers).headers['etag']
        denied=self.simulate_patch(path,json={'name':'Missing guard'},headers=self.headers)
        self.assertEqual(denied.status_code,400,denied.text)
        saved=self.simulate_patch(path,json={'name':'Studio saved'},headers={**self.headers,'If-Match':token})
        self.assertEqual(saved.status_code,200,saved.text)
        stale=self.simulate_patch(path,json={'name':'Stale'},headers={**self.headers,'If-Match':token})
        self.assertEqual(stale.status_code,412,stale.text)
        self.assertEqual(self.simulate_get(self.path,headers=self.headers).json['name'],'Studio saved')
        admin={'X-Auth-UID':self.admin_cookie['uid'],'X-Auth-Cookie':self.admin_cookie['id']}
        self.assertEqual(self.simulate_get(path,headers=admin).status_code,401)
