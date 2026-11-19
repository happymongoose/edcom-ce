"""Real-Redis isolated transfer tests; never reset the cache or account counters."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import sys
import unittest
from unittest.mock import patch
import shortuuid
import test_base
from api.shared.utils import redis_connect

sys.path.insert(0, '/scripts')
import migrate_domain_throttle_counters as migration


class CounterMigrationTest(unittest.TestCase):
    def setUp(self):
        self.rdb = redis_connect()
        self.customer = shortuuid.uuid()
        self.other = shortuuid.uuid()
        self.admin = shortuuid.uuid()
        self.route = shortuuid.uuid()
        self.namespace = 'counter-migration-test:' + self.customer
        self.sources = []

    def tearDown(self):
        keys = self.sources + list(self.rdb.scan_iter(self.namespace + '*'))
        if keys:
            self.rdb.delete(*keys)

    def source(self, period='hour', cid=None, route=None, domain='Example-With-Hyphen.INVALID', slot='12', amount=7):
        key = f"sendrate{period}-{cid or self.customer}-{self.route if route is None else route}-{domain}:{slot}"
        self.sources.append(key)
        self.rdb.set(key, amount, ex=3600)
        return key

    def inventory(self):
        def scan(match, count):
            return [k.encode() for k in self.sources if k.startswith(match.split('*')[0])] * 2
        with patch.object(self.rdb, 'scan_iter', side_effect=scan):
            return migration.inventory(self.rdb, {self.customer: self.admin, self.other: self.admin}, self.namespace)

    def target(self, period='hour', admin=None):
        stamp, _ = migration.bucket(datetime.now(timezone.utc), period)
        return f'{self.namespace}:{admin or self.admin}:example-with-hyphen.invalid:{period}:{stamp}'

    def test_adds_accounts_routes_and_buckets_preserves_new_sends_and_account_limits(self):
        self.source(amount=7)
        self.source(cid=self.other, route=shortuuid.uuid(), amount=3)
        self.source(slot='11', amount=2)
        rows = self.inventory()
        # scan duplicates and the three period scans cannot duplicate admissions.
        self.assertEqual(len(rows), 3)
        target = self.target()
        self.rdb.set(target, 5, ex=3600)
        account = 'sendratehour-' + self.customer + ':12'
        self.sources.append(account)
        self.rdb.set(account, 29, ex=3600)
        result = migration.transfer(self.rdb, rows, self.namespace)
        self.assertEqual(result['usage_added_by_period'], {'hour': 12})
        self.assertEqual(int(self.rdb.get(target)), 17)
        self.assertEqual(int(self.rdb.get(account)), 29)
        self.assertTrue(0 < self.rdb.ttl(target) <= 3600)
        self.assertEqual(migration.transfer(self.rdb, rows, self.namespace)['counters_transferred'], 0)
        self.assertEqual(int(self.rdb.get(target)), 17)
        self.assertEqual(self.rdb.hlen(self.namespace + ':legacy-import:' + self.admin), 3)

    def test_real_concurrent_reruns_copy_each_source_exactly_once(self):
        self.source(amount=7)
        rows = self.inventory()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: migration.transfer(self.rdb, rows, self.namespace), range(20)))
        self.assertEqual(sum(r['counters_transferred'] for r in results), 1)
        self.assertEqual(int(self.rdb.get(self.target())), 7)

    def test_atomic_transfer_reads_current_source_and_preserves_concurrent_new_counter(self):
        key = self.source(amount=7)
        rows = self.inventory()
        self.rdb.incrby(key, 2)
        migration.transfer(self.rdb, rows, self.namespace)
        self.assertEqual(int(self.rdb.get(self.target())), 9)
        self.rdb.set(key, 1, ex=60)
        with self.assertRaisesRegex(Exception, 'recreated'):
            migration.transfer(self.rdb, rows, self.namespace)
        self.assertEqual(int(self.rdb.get(self.target())), 9)
        self.assertEqual(int(self.rdb.get(key)), 1)

    def test_invalid_target_fails_before_source_or_receipt_changes(self):
        key = self.source()
        rows = self.inventory()
        self.rdb.set(self.target(), 'bad', ex=100)
        with self.assertRaisesRegex(Exception, 'Invalid shared'):
            migration.transfer(self.rdb, rows, self.namespace)
        self.assertEqual(int(self.rdb.get(key)), 7)
        self.assertEqual(self.rdb.hlen(self.namespace + ':legacy-import:' + self.admin), 0)
        self.assertEqual(self.rdb.get(self.target()), b'bad')

    def test_preview_is_readonly_expired_sources_skip_and_default_route_is_supported(self):
        key = self.source(route='')
        rows = self.inventory()
        self.assertEqual(int(self.rdb.get(key)), 7)
        self.assertFalse(self.rdb.exists(self.target()))
        self.rdb.delete(key)
        self.assertEqual(migration.transfer(self.rdb, rows, self.namespace)['counters_transferred'], 0)

    def test_invalid_source_and_unknown_ownership_fail_closed(self):
        key = self.source(amount=-1)
        with self.assertRaisesRegex(ValueError, 'Invalid legacy'):
            self.inventory()
        self.rdb.set(key, 3, ex=60)
        with patch.object(self.rdb, 'scan_iter', side_effect=lambda match, count: [key.encode()] if key.startswith(match.split('*')[0]) else []):
            with self.assertRaisesRegex(ValueError, 'owner'):
                migration.inventory(self.rdb, {}, self.namespace)
        self.assertEqual(int(self.rdb.get(key)), 3)

    def test_admins_and_periods_are_independent(self):
        key = self.source(period='min', slot='30')
        rows = self.inventory()
        other_admin = shortuuid.uuid()
        migration.transfer(self.rdb, [dict(rows[0], owner=other_admin)], self.namespace)
        self.assertEqual(int(self.rdb.get(self.target('minute', other_admin))), 7)
        self.assertFalse(self.rdb.exists(self.target('minute')))
        self.assertFalse(self.rdb.exists(key))

    def test_utc_boundaries_including_daily_0700_reset(self):
        def at(hour, minute=0):
            return datetime(2026, 11, 19, hour, minute, tzinfo=timezone.utc)
        self.assertEqual(migration.bucket(at(12, 30), 'minute'), ('202611191230', int(at(12, 31).timestamp())))
        self.assertEqual(migration.bucket(at(12, 30), 'hour'), ('2026111912', int(at(13).timestamp())))
        self.assertEqual(migration.bucket(at(6, 59), 'day'), ('20261118', int(at(7).timestamp())))
        stamp, end = migration.bucket(at(7), 'day')
        self.assertEqual(stamp, '20261119')
        self.assertEqual(end, int(datetime(2026, 11, 20, 7, tzinfo=timezone.utc).timestamp()))
