from test_base import TestBase


class TestWorkspaceOverview(TestBase):
    def headers(self, cookie):
        return {'X-Auth-UID': cookie['uid'], 'X-Auth-Cookie': cookie['id']}

    def test_requires_authentication(self):
        self.assertEqual(self.simulate_get('/api/workspace/overview').status_code, 401)

    def test_identity_is_current_scoped_company_not_the_administrator_profile(self):
        headers=self.headers(self.admin_cookie);headers['X-Auth-Impersonate']=self.user_cookie['cid']
        result=self.simulate_get('/api/workspace/identity',headers=headers)
        self.assertEqual(result.status_code,200,result.text)
        expected=self.db.single("select data->>'name' from companies where id=%s",self.user_cookie['cid'])
        self.assertEqual(result.json,{'name':expected,'workspace':'customer'})

    def test_customer_results_are_bounded_scoped_and_do_not_contain_message_bodies(self):
        cid = self.user_cookie['cid']
        prefix = 'ui-overview-fixture-'
        try:
            for number in range(9):
                self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',
                                prefix + str(number), cid, {'subject': 'Owned ' + str(number), 'rawText': 'PRIVATE BODY', 'modified': '9999-' + str(number)})
            self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)', prefix + 'foreign', self.admin_cookie['cid'],
                            {'subject': 'FOREIGN PRIVATE NAME', 'modified': '99999'})
            result = self.simulate_get('/api/workspace/overview', headers=self.headers(self.user_cookie))
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json['workspace'], 'customer')
            self.assertLessEqual(len(result.json['emails']), 6)
            self.assertLessEqual(len(result.json['automations']), 5)
            self.assertNotIn('PRIVATE BODY', result.text)
            self.assertNotIn('FOREIGN PRIVATE NAME', result.text)
            self.assertIn('no-store', result.headers['cache-control'].split(', '))
        finally:
            self.db.execute('delete from campaigns where id like %s', prefix + '%')

    def test_administrator_gets_provider_scoped_summary_not_customer_content(self):
        result = self.simulate_get('/api/workspace/overview', headers=self.headers(self.admin_cookie))
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json['workspace'], 'administration')
        expected = self.db.single("select count(*) from companies where cid=%s and coalesce(data->>'admin','false')!='true'", self.admin_cookie['cid'])
        self.assertEqual(result.json['customers'], expected)
        self.assertNotIn('emails', result.json)

    def test_impersonation_uses_customer_scope(self):
        headers = self.headers(self.admin_cookie)
        headers['X-Auth-Impersonate'] = self.user_cookie['cid']
        result = self.simulate_get('/api/workspace/overview', headers=headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json['workspace'], 'customer')
        self.assertNotIn('customers', result.json)

    def test_search_keeps_type_identity_and_account_scope_without_exposing_bodies(self):
        ident='ui-search-fixture';cid=self.user_cookie['cid']
        try:
            for table in ('campaigns','txntemplates'):
                self.db.execute('insert into '+table+'(id,cid,data) values(%s,%s,%s)',ident,cid,{'name':'ui-search-unique','rawText':'PRIVATE BODY'})
            self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',ident+'-foreign',self.admin_cookie['cid'],{'name':'ui-search-unique FOREIGN'})
            result=self.user_get('/api/workspace/search?q=ui-search-unique')
            self.assertEqual({row['type'] for row in result['results']},{'email','transactional'})
            self.assertEqual(len(result['results']),2)
            self.assertNotIn('PRIVATE BODY',str(result));self.assertNotIn('FOREIGN',str(result))
            self.assertEqual(self.user_get('/api/workspace/search?q=x')['results'],[])
            invalid=self.simulate_get('/api/workspace/search',params={'q':'x'*161},headers=self.headers(self.user_cookie))
            self.assertEqual(invalid.status_code,400)
            self.assertEqual(self.simulate_get('/api/workspace/search?q=ui-search').status_code,401)
        finally:
            for table in ('campaigns','txntemplates'):
                self.db.execute('delete from '+table+' where id in (%s,%s)',ident,ident+'-foreign')

    def test_email_directory_projects_metadata_filters_pages_and_scopes_same_ids(self):
        prefix='ui-directory-fixture-';cid=self.user_cookie['cid']
        try:
            for number in range(27):
                self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',prefix+str(number),cid,
                    {'name':'UI directory '+str(number).zfill(2),'rawText':'PRIVATE BODY','modified':'2026-11-09','sent_at':'2026-11-08' if number==0 else None})
            self.db.execute('insert into txntemplates(id,cid,data) values(%s,%s,%s)',prefix+'0',cid,{'name':'UI directory template','secret':'PRIVATE BODY'})
            self.db.execute('insert into campaigns(id,cid,data) values(%s,%s,%s)',prefix+'foreign',self.admin_cookie['cid'],{'name':'UI directory FOREIGN'})
            response=self.user_get('/api/workspace/emails?q=UI%20directory&sort=name')
            self.assertEqual(response['total'],28);self.assertEqual(response['pages'],2);self.assertEqual(len(response['emails']),25)
            self.assertNotIn('PRIVATE BODY',str(response));self.assertNotIn('FOREIGN',str(response))
            second=self.user_get('/api/workspace/emails?q=UI%20directory&sort=name&page=2')
            self.assertEqual(len(second['emails']),3)
            self.assertFalse({(x['type'],x['id']) for x in response['emails']} & {(x['type'],x['id']) for x in second['emails']})
            self.assertEqual(self.user_get('/api/workspace/emails?q=UI%20directory&status=sent')['total'],1)
            self.assertEqual(self.user_get('/api/workspace/emails?q=UI%20directory&type=transactional')['total'],1)
            self.assertEqual(self.user_get('/api/workspace/emails?q=no-such-ui-fixture&page=100')['page'],1)
            for query in ('sort=rawText','type=foreign','page=-1','status=published','q='+('x'*161)):
                result=self.simulate_get('/api/workspace/emails?'+query,headers=self.headers(self.user_cookie))
                self.assertEqual(result.status_code,400,result.text)
            self.assertEqual(self.simulate_get('/api/workspace/emails',headers=self.headers(self.admin_cookie)).status_code,401)
            self.assertEqual(self.simulate_get('/api/workspace/emails').status_code,401)
        finally:
            for table in ('campaigns','txntemplates'):self.db.execute('delete from '+table+' where id like %s',prefix+'%')
