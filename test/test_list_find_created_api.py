"""Creation metadata through the actual list endpoint and PostgreSQL selector."""
from uuid import uuid4
from test_base import TestBase


class TestListFindCreatedAPI(TestBase):
    def setUp(self):
        super().setUp()
        self.cid=self.user_cookie['cid']
        self.lst=self.user_post('/api/lists',json={'name':'Owned created-date fixture'})
        self.ids=[]
        for index,stamp in enumerate((9,100)):
            email='created-'+uuid4().hex+'@example.invalid'
            ident=self.db.single(f'''insert into contacts."contacts_{self.cid}"
                (email,added,props) values(%s,%s,%s) returning contact_id''',email,stamp,
                {'Added':['Customer-authored field'],'School.Name':[['Oak','Ash'][index]]})
            self.ids.append(ident)
            self.db.execute(f'insert into contacts."contact_lists_{self.cid}"(contact_id,list_id) values(%s,%s)',ident,self.lst['id'])
        self.db.lists.patch(self.lst['id'],{'count':2})
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for ident in self.ids:
            self.db.execute(f'delete from contacts."contact_lists_{self.cid}" where contact_id=%s',ident)
            self.db.execute(f'delete from contacts."contacts_{self.cid}" where contact_id=%s',ident)
        self.db.execute('delete from lists where id=%s',self.lst['id'])
        self.db.close()

    def find(self,modern):
        response=self.user_post('/api/lists/'+self.lst['id']+'/find',json={'operator':'and','parts':[],
            'sort':{'id':'!!added' if modern else 'Email','desc':modern},'include_added':modern})
        if 'id' in response:response=self.user_get('/api/listfind/'+response['id'])
        return response['result']

    def test_creation_timestamp_is_independent_of_custom_fields_and_sorts_numerically(self):
        result=self.find(True)
        self.assertEqual(1,result['metadata_version'])
        self.assertEqual(['100','9'],[row['!!added'] for row in result['rows']])
        self.assertEqual('Ash',result['rows'][0]['School.Name'])
        self.assertTrue(all(row['Added']=='Customer-authored field' for row in result['rows']))
        self.assertEqual(['Email','!!added'],result['allprops'][:2])
        self.assertEqual(1,result['allprops'].count('Email'))
        self.assertEqual(2,self.db.single(f'select count(*) from contacts."contact_lists_{self.cid}" where list_id=%s',self.lst['id']))
        self.assertEqual([9,100],sorted(self.db.single(f'select added from contacts."contacts_{self.cid}" where contact_id=%s',ident) for ident in self.ids))

    def test_legacy_http_clients_keep_the_original_rows_and_headers(self):
        result=self.find(False)
        self.assertNotIn('!!added',result['allprops'])
        self.assertTrue(all('!!added' not in row for row in result['rows']))
