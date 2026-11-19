"""Admin-only rule management and atomic shared receiving-domain counters."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest.mock import patch
import shortuuid
import test_base
from api.shared import send
from api.shared.db import DB
from api.shared.utils import redis_connect
from api.migrations import global_domain_throttles


class TestSharedDomainCounters(unittest.TestCase):
    def setUp(self):
        self.identity = shortuuid.uuid()
        self.prefix = 'domain-throttle-test:' + self.identity
        self.namespace = patch.object(send, 'DOMAIN_THROTTLE_NAMESPACE', self.prefix)
        self.namespace.start()
        self.clock = patch.object(send, 'datetime')
        self.time = self.clock.start()
        self.time.now.return_value = datetime(2026, 11, 19, 12, 30, tzinfo=timezone.utc)
        self.env = patch.dict('os.environ', {'transactional_reserve_percent': '0'})
        self.env.start()
        self.rdb = redis_connect()
        self.a = {'id': self.identity + '-a', 'cid': self.identity + '-admin', 'tzoffset': -480}
        self.b = {'id': self.identity + '-b', 'cid': self.identity + '-admin', 'tzoffset': 660}

    def tearDown(self):
        keys = list(self.rdb.scan_iter('*' + self.identity + '*'))
        if keys: self.rdb.delete(*keys)
        self.namespace.stop()
        self.clock.stop()
        self.env.stop()

    def admit(self, company, rules, amount=100, route='route-a', domain='example.invalid', **kwargs):
        return send.check_send_limit(company, route, domain, rules, amount, **kwargs)

    def test_each_limit_combines_all_accounts_routes_and_customer_timezones(self):
        for field in ('minlimit', 'hourlimit', 'daylimit'):
            rules = [{'route': 'old-customer-route', 'domainsparsed': ['example.invalid'], field: 5}]
            self.assertEqual(self.admit(self.a, rules, 3), 3)
            self.assertEqual(self.admit(self.b, rules, 3, route='different-route'), 2)
            self.assertEqual(self.admit(self.a, rules, 1, route='third-route'), 0)
            self.assertEqual(self.admit(self.b, rules, 2, domain='another.invalid'), 2)
            self.rdb.delete(*list(self.rdb.scan_iter(self.prefix + ':*')))

    def test_concurrent_customers_cannot_exceed_shared_cap(self):
        rules = [{'domainsparsed': ['*'], 'hourlimit': 37}]
        def request(index):
            return self.admit(self.a if index % 2 else self.b, rules, 1, route='route-' + str(index % 3))
        with ThreadPoolExecutor(max_workers=8) as pool:
            admitted = list(pool.map(request, range(120)))
        self.assertEqual(sum(admitted), 37)
        self.assertEqual(self.admit(self.b, rules, 1), 0)

    def test_domains_are_independent_case_normalized_and_exact_rules_keep_precedence(self):
        rules = [{'domainsparsed': ['*.invalid'], 'hourlimit': 1},
                 {'domainsparsed': ['example.invalid'], 'hourlimit': 5}]
        self.assertEqual(self.admit(self.a, rules, 3, domain='EXAMPLE.INVALID'), 3)
        self.assertEqual(self.admit(self.b, rules, 3), 2)
        self.assertEqual(self.admit(self.b, rules, 2, domain='other.invalid'), 1)
        self.assertEqual(self.admit(self.a, rules, 1, domain='other.invalid'), 0)

    def test_utc_minute_reset_retains_hour_budget_and_daily_reset_is_0700_utc(self):
        rules = [{'domainsparsed': ['*'], 'minlimit': 2, 'hourlimit': 3}]
        self.assertEqual(self.admit(self.a, rules), 2)
        self.time.now.return_value = datetime(2026, 11, 19, 12, 31, tzinfo=timezone.utc)
        self.assertEqual(self.admit(self.b, rules), 1)
        self.assertEqual(self.admit(self.a, rules), 0)
        self.time.now.return_value = datetime(2026, 11, 20, 6, 59, tzinfo=timezone.utc)
        rules = [{'domainsparsed': ['*'], 'daylimit': 2}]
        self.assertEqual(self.admit(self.a, rules), 2)
        self.assertEqual(self.admit(self.b, rules), 0)
        self.time.now.return_value = datetime(2026, 11, 20, 7, 0, tzinfo=timezone.utc)
        self.assertEqual(self.admit(self.b, rules), 2)

    def test_account_limits_billing_and_transactional_bypass_remain_separate(self):
        rules = [{'domainsparsed': ['*'], 'hourlimit': 4}]
        self.a['minlimit'] = 2
        self.b['minlimit'] = 10
        self.assertEqual(self.admit(self.a, rules), 2)
        self.assertEqual(self.admit(self.b, rules), 2)
        self.assertEqual(self.admit(self.b, rules), 0)
        self.assertEqual(self.admit(self.b, rules, 3, transactional=True), 3)
        self.assertEqual(self.admit(self.a, rules, 1, transactional=True), 0)
        paid = dict(self.b, id=self.identity + '-paid', paid=True)
        self.rdb.set('credits-' + paid['id'], 20)
        self.assertEqual(self.admit(paid, rules, 1), 0)
        self.assertEqual(int(self.rdb.get('credits-' + paid['id'])), 20)
        self.assertEqual(self.admit(paid, rules, 2, transactional=True), 2)
        self.assertEqual(int(self.rdb.get('credits-' + paid['id'])), 18)

    def test_modern_automation_domain_only_calls_share_the_budget_without_double_billing(self):
        rules = [{'domainsparsed': ['*'], 'daylimit': 3}]
        self.a.update(paid=True, minlimit=0)
        self.rdb.set('credits-' + self.a['id'], 10)
        self.assertEqual(self.admit(self.a, rules, 2, domain_only=True), 2)
        self.assertEqual(self.admit(self.b, rules, 2, domain_only=True), 1)
        self.assertEqual(self.admit(self.a, rules, 1, domain_only=True), 0)
        self.assertEqual(int(self.rdb.get('credits-' + self.a['id'])), 10)
        self.assertEqual(list(self.rdb.scan_iter('sendratemin-' + self.a['id'] + ':*')), [])

    def test_independent_admin_accounts_do_not_share_counters(self):
        rules = [{'domainsparsed': ['*'], 'hourlimit': 2}]
        self.assertEqual(self.admit(self.a, rules), 2)
        other = {'id': self.identity + '-other-customer', 'cid': self.identity + '-other-admin'}
        self.assertEqual(self.admit(other, rules), 2)
        self.assertEqual(self.admit(self.b, rules), 0)


class TestGlobalDomainThrottleAPI(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.ids = []
        self.auth_fixture = None
        self.admin = {'X-Auth-UID': self.admin_cookie['uid'], 'X-Auth-Cookie': self.admin_cookie['id']}
        self.customer = {'X-Auth-UID': self.user_cookie['uid'], 'X-Auth-Cookie': self.user_cookie['id']}
        self.impersonated = dict(self.admin, **{'X-Auth-Impersonate': self.user_cookie['cid']})
        self.domain = shortuuid.uuid().lower() + '.invalid'

    def tearDown(self):
        if self.ids: self.db.execute('delete from domainthrottles where id=any(%s)', self.ids)
        if self.auth_fixture:
            company, user, cookie = self.auth_fixture
            self.db.execute('delete from userlogs where cid=%s', company)
            self.db.execute('delete from cookies where id=%s', cookie)
            self.db.execute('delete from users where id=%s', user)
            self.db.execute('delete from companies where id=%s', company)
        super().tearDown()

    def create(self, **overrides):
        doc = dict(domains=self.domain, minlimit=None, hourlimit=12, daylimit=24, active=True)
        doc.update(overrides)
        response = self.simulate_post('/api/domainthrottles', headers=self.admin, json=doc)
        self.assertEqual(response.status_code, 201, response.text)
        self.ids.append(response.json['id'])
        return response.json

    def test_admin_crud_validation_and_global_readback(self):
        rule = self.create()
        self.assertEqual(rule['cid'], self.admin_cookie['cid'])
        self.assertIn(rule['id'], [item['id'] for item in self.simulate_get('/api/domainthrottles', headers=self.admin).json])
        url = '/api/domainthrottles/' + rule['id']
        self.assertEqual(self.simulate_get(url, headers=self.admin).json['hourlimit'], 12)
        response = self.simulate_patch(url, headers=self.admin, json={'hourlimit': 0, 'active': False})
        self.assertEqual(response.status_code, 200, response.text)
        stored = self.simulate_get(url, headers=self.admin).json
        self.assertEqual(stored['hourlimit'], 0)
        self.assertFalse(stored['active'])
        for values in ({'minlimit': -1}, {'hourlimit': True}, {'daylimit': 1.5}, {'domains': 'https://example.com'}, {'domains': ' '}, {'domains': '@example.com'}):
            self.assertEqual(self.simulate_patch(url, headers=self.admin, json=values).status_code, 400, values)
        self.assertEqual(self.simulate_delete(url, headers=self.admin).status_code, 200)
        self.assertIsNone(self.db.single('select id from domainthrottles where id=%s', rule['id']))

    def test_customers_and_impersonated_admins_cannot_read_or_mutate(self):
        rule = self.create()
        url = '/api/domainthrottles/' + rule['id']
        for headers in (self.customer, self.impersonated):
            for action in (
                lambda: self.simulate_get('/api/domainthrottles', headers=headers),
                lambda: self.simulate_get(url, headers=headers),
                lambda: self.simulate_post('/api/domainthrottles', headers=headers, json={'domains': self.domain, 'active': True}),
                lambda: self.simulate_patch(url, headers=headers, json={'active': False}),
                lambda: self.simulate_delete(url, headers=headers),
            ):
                self.assertEqual(action().status_code, 401)
        self.assertTrue(self.simulate_get(url, headers=self.admin).json['active'])

    def test_admin_ownership_cross_account_denial_role_revocation_and_account_move(self):
        company, user, cookie = shortuuid.uuid(), shortuuid.uuid(), shortuuid.uuid()
        self.auth_fixture = (company, user, cookie)
        self.db.execute('insert into companies(id,cid,data) values (%s,%s,%s)',company,company,{'admin': True, 'name': 'Owned throttle admin fixture'})
        self.db.execute('insert into users(id,cid,data) values (%s,%s,%s)',user,company,{'admin': True, 'username': company.lower()+'@fixture.invalid'})
        self.db.execute('insert into cookies(id,cid,data) values (%s,%s,%s)',cookie,company,{'uid': user, 'admin': True})
        headers = {'X-Auth-UID': user, 'X-Auth-Cookie': cookie}
        own = self.simulate_post('/api/domainthrottles', headers=headers, json={'domains': self.domain, 'active': False})
        self.assertEqual(own.status_code, 201, own.text)
        self.ids.append(own.json['id'])
        first = self.create()
        entries = self.simulate_get('/api/domainthrottles', headers=headers)
        self.assertEqual(entries.status_code, 200)
        self.assertEqual([item['id'] for item in entries.json], [own.json['id']])
        url = '/api/domainthrottles/' + first['id']
        self.assertEqual(self.simulate_get(url, headers=headers).status_code, 403)
        self.assertEqual(self.simulate_patch(url, headers=headers, json={'active': False}).status_code, 403)
        self.assertEqual(self.simulate_delete(url, headers=headers).status_code, 403)
        self.assertTrue(self.simulate_get(url, headers=self.admin).json['active'])
        self.db.execute('update users set data=data||%s where id=%s', {'admin': False}, user)
        self.assertEqual(self.simulate_get('/api/domainthrottles', headers=headers).status_code, 401)
        self.db.execute('update users set data=data||%s where id=%s', {'admin': True}, user)
        self.assertEqual(self.simulate_get('/api/domainthrottles', headers=headers).status_code, 200)
        self.db.execute('update users set cid=%s where id=%s', self.admin_cookie['cid'], user)
        self.assertEqual(self.simulate_get('/api/domainthrottles', headers=headers).status_code, 401)
        self.db.execute('update users set cid=%s where id=%s', company, user)
        self.assertEqual(self.simulate_get('/api/domainthrottles', headers=headers).status_code, 200)

    def test_loader_preserves_legacy_rules_and_shares_all_active_rules(self):
        first = self.create()
        legacy = shortuuid.uuid()
        self.ids.append(legacy)
        self.db.execute('insert into domainthrottles(id,cid,data) values (%s,%s,%s)',legacy,self.user_cookie['cid'],
                        {'domains': self.domain, 'route': 'former-route', 'active': True, 'hourlimit': 9})
        global_domain_throttles.run(self.db)
        disabled = self.create(active=False)
        for cid in (self.user_cookie['cid'], 'another-account'):
            self.db.set_cid(cid)
            rules = send.load_domain_throttles(self.db, {'id': cid, 'cid': self.admin_cookie['cid']})
            selected = {item['id']: item for item in rules if item['id'] in self.ids}
            self.assertEqual(set(selected), {first['id'], legacy})
            self.assertEqual(selected[legacy]['cid'], self.admin_cookie['cid'])
            self.assertEqual(selected[legacy]['legacy_customer_id'], self.user_cookie['cid'])
            self.assertEqual(selected[legacy]['domainsparsed'], [self.domain])
            self.assertIsNone(self.db.get_cid())

    def test_migration_is_idempotent_and_retains_existing_rules(self):
        self.db.execute('create temporary table domainthrottles(id text primary key,cid text not null,data jsonb not null)')
        try:
            original = {'domains': self.domain, 'route': 'original-route', 'hourlimit': 3, 'active': True}
            self.db.execute('insert into domainthrottles values (%s,%s,%s)','owned-legacy',self.user_cookie['cid'],original)
            global_domain_throttles.run(self.db)
            global_domain_throttles.run(self.db)
            self.assertEqual(self.db.row('select cid,data from domainthrottles where id=%s','owned-legacy'), (self.admin_cookie['cid'], dict(original, legacy_customer_id=self.user_cookie['cid'])))
            self.db.execute('insert into domainthrottles values (%s,%s,%s)','owned-admin',self.admin_cookie['cid'],{'domains': self.domain, 'active': False})
            self.assertEqual(self.db.single('select cid from domainthrottles where id=%s','owned-admin'), self.admin_cookie['cid'])
        finally:
            self.db.execute('drop table pg_temp.domainthrottles')
