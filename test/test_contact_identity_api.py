"""Stable identity lookup through the authenticated API and actual PostgreSQL."""
from uuid import uuid4
from test_base import TestBase
from api.shared.contacts import initialize_cid


class TestContactIdentityAPI(TestBase):
    def setUp(self):
        super().setUp()
        self.cid = self.user_cookie['cid']
        self.other = 'identity' + uuid4().hex[:12]
        initialize_cid(self.db, self.other)
        self.email = 'identity-' + uuid4().hex + '@example.invalid'
        self.ident = self.db.single(f'''insert into contacts."contacts_{self.cid}"
            (email,added,props) values (%s,0,'{{}}') returning contact_id''', self.email)
        self.db.execute(f'''insert into contacts."contacts_{self.other}"
            (contact_id,email,added,props) values (%s,'other@example.invalid',0,'{{}}')''', self.ident)
        self.headers = {'X-Auth-UID': self.user_cookie['uid'], 'X-Auth-Cookie': self.user_cookie['id']}
        self.path = '/api/contacts/by-id/' + str(self.ident)
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.db.execute(f'delete from contacts."contacts_{self.cid}" where contact_id=%s', self.ident)
        for prefix in ('contact_send_logs_', 'contact_click_logs_', 'contact_open_logs_',
                       'contact_values_', 'contact_supplists_', 'contact_lists_', 'contacts_'):
            self.db.execute(f'drop table contacts."{prefix}{self.other}"')
        self.db.execute('delete from contacts.contacts_hashlimit where cid=%s', self.other)
        self.db.close()

    def test_identity_survives_email_change_and_is_account_scoped(self):
        result = self.simulate_get(self.path, headers=self.headers)
        self.assertEqual(200, result.status_code, result.text)
        self.assertEqual({'contact_id': self.ident, 'email': self.email}, result.json)
        self.assertIn('no-store', result.headers['cache-control'])
        changed = 'changed-' + self.email
        self.db.execute(f'update contacts."contacts_{self.cid}" set email=%s where contact_id=%s', changed, self.ident)
        self.assertEqual(changed, self.simulate_get(self.path, headers=self.headers).json['email'])
        self.db.execute(f'delete from contacts."contacts_{self.cid}" where contact_id=%s', self.ident)
        # The same numeric ID still exists in another account: it must stay private.
        self.assertEqual(404, self.simulate_get(self.path, headers=self.headers).status_code)

    def test_authentication_and_id_validation(self):
        self.assertIn(self.simulate_get(self.path).status_code, (401, 403))
        for ident in ('0', '-1', 'abc', '2147483648', '1.0'):
            with self.subTest(ident=ident):
                self.assertEqual(400, self.simulate_get('/api/contacts/by-id/' + ident, headers=self.headers).status_code)
