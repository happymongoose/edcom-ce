import test_base

class TestCurrentSessionAuthority(test_base.TestBase):
    def headers(self,cookie):
        return {'X-Auth-UID':cookie['uid'],'X-Auth-Cookie':cookie['id']}
    def test_moved_user_cannot_keep_old_tenant_cookie(self):
        uid=self.user_cookie['uid'];old=self.db.users.get(uid)['cid']
        try:
            self.db.execute('update users set cid=%s where id=%s',self.admin_cookie['cid'],uid)
            self.assertEqual(self.simulate_get('/api/lists',headers=self.headers(self.user_cookie)).status_code,401)
        finally:self.db.execute('update users set cid=%s where id=%s',old,uid)
    def test_revoked_admin_role_invalidates_old_admin_cookie(self):
        cid=self.admin_cookie['uid'];old=self.db.users.get(cid).get('admin',False)
        try:
            self.db.users.patch(cid,{'admin':False})
            self.assertEqual(self.simulate_get('/api/companies',headers=self.headers(self.admin_cookie)).status_code,401)
        finally:self.db.users.patch(cid,{'admin':old})
    def test_old_cookie_cannot_impersonate_after_admin_role_is_revoked(self):
        cid=self.admin_cookie['uid'];old=self.db.users.get(cid).get('admin',False)
        try:
            self.db.users.patch(cid,{'admin':False})
            headers=dict(self.headers(self.admin_cookie),**{'X-Auth-Impersonate':self.user_cookie['cid']})
            self.assertEqual(self.simulate_get('/api/lists',headers=headers).status_code,401)
        finally:self.db.users.patch(cid,{'admin':old})
    def test_promoted_account_requires_new_session(self):
        cid=self.user_cookie['uid'];old=self.db.users.get(cid).get('admin',False)
        try:
            self.db.users.patch(cid,{'admin':True})
            self.assertEqual(self.simulate_get('/api/lists',headers=self.headers(self.user_cookie)).status_code,401)
        finally:self.db.users.patch(cid,{'admin':old})
    def test_cookie_cannot_be_rebound_to_another_current_user(self):
        headers=self.headers(self.user_cookie);headers['X-Auth-UID']=self.admin_cookie['uid']
        self.assertEqual(self.simulate_get('/api/lists',headers=headers).status_code,401)
    def test_unchanged_admin_can_still_impersonate_customer(self):
        headers=dict(self.headers(self.admin_cookie),**{'X-Auth-Impersonate':self.user_cookie['cid']})
        self.assertEqual(self.simulate_get('/api/lists',headers=headers).status_code,200)
    def test_admin_cannot_impersonate_another_providers_customer(self):
        import shortuuid
        provider=shortuuid.uuid();customer=shortuuid.uuid()
        self.db.execute("insert into companies(id,data) values(%s,%s)",provider,{'name':'Foreign fixture provider','admin':True})
        self.db.execute("insert into companies(id,cid,data) values(%s,%s,%s)",customer,provider,{'name':'Foreign fixture customer','admin':False})
        try:
            headers=dict(self.headers(self.admin_cookie),**{'X-Auth-Impersonate':customer})
            self.assertEqual(self.simulate_get('/api/lists',headers=headers).status_code,401)
        finally:self.db.execute("delete from companies where id=any(%s)",[customer,provider])
    def test_customer_view_cannot_impersonate_a_provider_account(self):
        headers=dict(self.headers(self.admin_cookie),**{'X-Auth-Impersonate':self.admin_cookie['cid']})
        self.assertEqual(self.simulate_get('/api/lists',headers=headers).status_code,401)
    def test_revoked_provider_role_invalidates_old_admin_cookie(self):
        cid=self.admin_cookie['cid'];old=self.db.companies.get(cid).get('admin',False)
        try:
            self.db.companies.patch(cid,{'admin':False})
            self.assertEqual(self.simulate_get('/api/companies',headers=self.headers(self.admin_cookie)).status_code,401)
        finally:self.db.companies.patch(cid,{'admin':old})
    def test_unchanged_user_and_admin_controls_still_work(self):
        self.assertEqual(self.simulate_get('/api/lists',headers=self.headers(self.user_cookie)).status_code,200)
        self.assertEqual(self.simulate_get('/api/companies',headers=self.headers(self.admin_cookie)).status_code,200)
