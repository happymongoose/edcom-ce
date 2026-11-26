"""Exercise the real existing-contact endpoint and PostgreSQL locking, without sends."""
from unittest.mock import patch
from uuid import uuid4

import psycopg2
from test_base import TestBase
from api.shared.db import DB
from api.shared import contacts


class TestExistingContactTagsAPI(TestBase):
    def setUp(self):
        super().setUp()
        self.cid = self.user_cookie['cid']
        self.db.set_cid(self.cid)
        self.email = 'tag-api-' + uuid4().hex + '@example.invalid'
        self.headers = {'X-Auth-UID': self.user_cookie['uid'], 'X-Auth-Cookie': self.user_cookie['id']}
        self.lst = self.user_post('/api/lists', json={'name': 'Owned tag safety fixture'})
        self.user_post('/api/lists/' + self.lst['id'] + '/feed', json={
            'email': self.email, 'tags': ['existing'], 'data': {'Name': 'Owned fixture'}, 'unsubscribe': True})
        self.ident = self.db.single(f'select contact_id from contacts."contacts_{self.cid}" where email=%s', self.email)
        self.path = '/api/contactdata/' + self.email + '/tags'
        self.webhooks = patch('api.contact_tags.send_webhooks').start()
        self.addCleanup(patch.stopall)
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for prefix in ('contact_values_', 'contact_lists_', 'contacts_'):
            self.db.execute(f'delete from contacts."{prefix}{self.cid}" where contact_id=%s', self.ident)
        for table in ('marketing_consent_events', 'marketing_consent_states', 'unsublogs'):
            self.db.execute('delete from ' + table + ' where cid=%s and email=%s', self.cid, self.email)
        self.db.execute('delete from automation_trigger_events where cid=%s and contact_id=%s', self.cid, self.ident)
        self.db.execute('delete from list_domains where list_id=%s', self.lst['id'])
        self.db.execute('delete from lists where cid=%s and id=%s', self.cid, self.lst['id'])
        self.db.close()

    def post(self, **delta):
        return self.simulate_post(self.path, headers=self.headers, json={'contact_id': self.ident, **delta})

    def tags(self):
        return [row[0] for row in self.db.execute(
            f'''select value from contacts."contact_values_{self.cid}"
                where contact_id=%s and type='tag' order by value''', self.ident).fetchall()]

    def protected_state(self):
        # Independent readback includes all profile, membership and consent fields.
        return {
            'contact': self.db.row(f'select * from contacts."contacts_{self.cid}" where contact_id=%s', self.ident),
            'lists': self.db.execute(f'select * from contacts."contact_lists_{self.cid}" where contact_id=%s order by list_id', self.ident).fetchall(),
            **{table: self.db.execute('select * from ' + table + ' where cid=%s and email=%s order by 1', self.cid, self.email).fetchall()
               for table in ('marketing_consent_states', 'marketing_consent_events', 'unsublogs')},
        }

    def test_http_delta_preserves_identity_profile_membership_and_suppression(self):
        before = self.protected_state()
        result = self.post(tags=['completed_semh_scorecard'])
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json, {'contact_id': self.ident, 'updated': True})
        self.assertEqual(result.headers['cache-control'], 'no-store, no-cache')
        self.assertEqual(self.tags(), ['completed_semh_scorecard', 'existing'])
        self.assertEqual(self.protected_state(), before)
        self.assertEqual(self.post(tags=['completed_semh_scorecard']).status_code, 200)
        self.assertEqual(self.tags(), ['completed_semh_scorecard', 'existing'])
        self.assertEqual(self.post(removetags=['completed_semh_scorecard']).status_code, 200)
        self.assertEqual(self.tags(), ['existing'])
        self.assertEqual(self.protected_state(), before)

    def test_missing_or_replaced_identity_never_imports_or_tags(self):
        response = self.simulate_post(self.path, headers=self.headers,
            json={'contact_id': self.ident + 1, 'tags': ['completed_semh_scorecard']})
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.tags(), ['existing'])
        self.db.execute(f'delete from contacts."contacts_{self.cid}" where contact_id=%s', self.ident)
        response = self.post(tags=['completed_semh_scorecard'])
        self.assertEqual(response.status_code, 404, response.text)
        self.assertIsNone(self.db.single(f'select contact_id from contacts."contacts_{self.cid}" where email=%s', self.email))

    def test_real_update_holds_contact_lock_against_concurrent_deletion(self):
        other = DB()
        self.addCleanup(other.close)
        real_update = contacts.update_tags

        def observed(*args, **kwargs):
            with other.transaction():
                other.execute("set local lock_timeout='100ms'")
                with self.assertRaises(psycopg2.errors.LockNotAvailable):
                    other.execute(f'delete from contacts."contacts_{self.cid}" where contact_id=%s', self.ident)
            return real_update(*args, **kwargs)

        with patch('api.contact_tags.contacts.update_tags', side_effect=observed):
            result = self.post(tags=['completed_semh_scorecard'])
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.tags(), ['completed_semh_scorecard', 'existing'])

    def test_failed_helper_rolls_back_real_tag_writes(self):
        real_update = contacts.update_tags

        def fail_after_write(*args, **kwargs):
            real_update(*args, **kwargs)
            raise RuntimeError('Owned rollback control')

        before = self.protected_state()
        with patch('api.contact_tags.contacts.update_tags', side_effect=fail_after_write):
            result = self.post(tags=['rollback_' + uuid4().hex])
        self.assertEqual(result.status_code, 500, result.text)
        self.assertEqual(self.tags(), ['existing'])
        self.assertEqual(self.protected_state(), before)
        self.webhooks.assert_not_called()

    def test_http_rejects_unauthenticated_and_import_fields_without_writes(self):
        self.assertEqual(self.simulate_post(self.path, json={'contact_id': self.ident, 'tags': ['new']}).status_code, 401)
        before = self.protected_state()
        for extra in ({'resubscribe': True}, {'data': {'Name': 'Changed'}}, {'lists': [self.lst['id']]}):
            self.assertEqual(self.post(tags=['new'], **extra).status_code, 400)
        self.assertEqual(self.tags(), ['existing'])
        self.assertEqual(self.protected_state(), before)

    def test_members_api_key_contract_and_admin_denial(self):
        user = self.db.users.get(self.user_cookie['uid'])
        result = self.simulate_post(self.path, headers={'X-Auth-APIKey': user['apikey']},
            json={'contact_id': self.ident, 'tags': ['completed_semh_scorecard']})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.user_get('/api/contactdata/' + self.email)['contact_id'], self.ident)
        self.assertIn('completed_semh_scorecard', self.user_get('/api/contactdata/' + self.email)['tags'])
        result = self.simulate_post(self.path, headers={
            'X-Auth-UID': self.admin_cookie['uid'], 'X-Auth-Cookie': self.admin_cookie['id']},
            json={'contact_id': self.ident, 'tags': ['admin_attempt']})
        self.assertEqual(result.status_code, 401, result.text)
        self.assertNotIn('admin_attempt', self.tags())
