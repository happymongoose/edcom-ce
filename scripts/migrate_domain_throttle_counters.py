#!/usr/bin/env python3
"""One-time, additive transfer of surviving legacy receiving-domain counters.

Default is read-only. Run in the deployed API container with --apply after all
old workers have retired. Never resets account limits, credits or shared usage.
Legacy local-time buckets lack timestamps: all surviving buckets are carried
conservatively into the current UTC bucket, potentially tightening this first
window. Only periods previously tracked by a domain rule can be recovered.
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

NAMESPACE = 'domain-throttle:v2'
MAX_COUNT = 9007199254740991
PERIODS = {'min': 'minute', 'hour': 'hour', 'day': 'day'}

# Validate every possible failure before writing: Redis scripts do not roll back
# earlier writes if a later command fails. Copy, receipt and removal are atomic.
TRANSFER = """
local source, target, receipt = KEYS[1], KEYS[2], KEYS[3]
local rt = redis.call('TYPE', receipt).ok
if rt ~= 'none' and rt ~= 'hash' then return redis.error_reply('Invalid receipt type') end
if redis.call('HEXISTS', receipt, source) == 1 then
  if redis.call('EXISTS', source) == 1 then return redis.error_reply('Legacy writer recreated an imported counter') end
  return {0, 0}
end
local st = redis.call('TYPE', source).ok
if st == 'none' then return {0, 0} end
if st ~= 'string' then return redis.error_reply('Invalid legacy counter type') end
local raw = redis.call('GET', source)
local amount = tonumber(raw)
local maximum = tonumber(ARGV[2])
if not amount or not string.match(raw, '^%d+$') or amount > maximum then
  return redis.error_reply('Invalid legacy counter value')
end
local tt = redis.call('TYPE', target).ok
if tt ~= 'none' and tt ~= 'string' then return redis.error_reply('Invalid shared counter type') end
local current = redis.call('GET', target) or '0'
local total = tonumber(current)
if not total or not string.match(current, '^%d+$') or total + amount > maximum then
  return redis.error_reply('Invalid shared counter value')
end
local ttl = redis.call('TTL', target)
if ttl == -1 then return redis.error_reply('Shared counter has no expiry') end
local now = tonumber(redis.call('TIME')[1])
local remaining = tonumber(ARGV[1]) - now
if remaining <= 0 then return redis.error_reply('UTC bucket changed; rerun command') end
redis.call('INCRBY', target, raw)
redis.call('EXPIRE', target, math.max(ttl, remaining))
redis.call('HSET', receipt, source, cjson.encode({target=target, amount=raw, at=now}))
redis.call('DEL', source)
return {1, amount}
"""


def bucket(now, period):
    now = now.astimezone(timezone.utc)
    if period == 'minute':
        start = now.replace(second=0, microsecond=0)
        return start.strftime('%Y%m%d%H%M'), int((start + timedelta(minutes=1)).timestamp())
    if period == 'hour':
        start = now.replace(minute=0, second=0, microsecond=0)
        return start.strftime('%Y%m%d%H'), int((start + timedelta(hours=1)).timestamp())
    start = (now - timedelta(hours=7)).replace(hour=0, minute=0, second=0, microsecond=0)
    return start.strftime('%Y%m%d'), int((start + timedelta(days=1, hours=7)).timestamp())


def inventory(rdb, companies, namespace=NAMESPACE):
    """Materialize and validate before apply. SCAN may return duplicate keys."""
    rows, seen = [], set()
    for short, period in PERIODS.items():
        prefix = 'sendrate' + short + '-'
        for raw in rdb.scan_iter(match=prefix + '*-*:*', count=1000):
            key = raw.decode() if isinstance(raw, bytes) else raw
            if key in seen:
                continue
            seen.add(key)
            cid, separator, tail = key[len(prefix):].partition('-')
            if not separator or cid not in companies:
                raise ValueError('Unrecognised legacy counter owner; no changes applied')
            route, separator, suffix = tail.partition('-')
            domain, colon, slot = suffix.rpartition(':')
            # Production selectors use shortuuid IDs (or the empty default).
            # Refuse ambiguous parsing rather than assigning usage to a wrong domain.
            if (not separator or not re.fullmatch(r'(?:[A-Za-z0-9]{22}|None)?', route)
                    or not colon or not slot.isdigit()
                    or not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?', domain)):
                raise ValueError('Unrecognised legacy domain counter format; no changes applied')
            value, ttl = rdb.get(key), rdb.ttl(key)
            if value is None or ttl == -2:
                continue
            if ttl < 0 or not re.fullmatch(rb'\d+', value) or int(value) > MAX_COUNT:
                raise ValueError('Invalid legacy domain counter or expiry; no changes applied')
            owner = companies[cid]
            receipt = namespace + ':legacy-import:' + owner
            if rdb.hexists(receipt, key):
                raise ValueError('Legacy writer recreated an imported counter; stop old workers')
            rows.append({'source': key, 'owner': owner, 'domain': domain.lower(),
                         'period': period, 'amount': int(value)})
    return rows


def transfer(rdb, rows, namespace=NAMESPACE):
    totals = Counter()
    copied = 0
    script = rdb.register_script(TRANSFER)
    for row in rows:
        stamp, end = bucket(datetime.now(timezone.utc), row['period'])
        target = f"{namespace}:{row['owner']}:{row['domain']}:{row['period']}:{stamp}"
        receipt = namespace + ':legacy-import:' + row['owner']
        changed, amount = script(keys=[row['source'], target, receipt], args=[end, MAX_COUNT])
        copied += changed
        totals[row['period']] += amount
    return {'counters_transferred': copied, 'usage_added_by_period': dict(totals)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Transfer and remove legacy domain counters atomically; default previews only')
    args = parser.parse_args()
    settings = Path('/config/edcom.json')
    if settings.is_file():
        for key, value in json.loads(settings.read_text()).get('app', {}).items():
            os.environ[key] = str(value)
    # The production standalone installation remaps database/cache endpoints in
    # its preserved bootstrap. Use exactly the same mapping as real API workers.
    if Path('/activation/migration_runtime.py').is_file():
        sys.path.insert(0, '/activation')
        from migration_runtime import configure_local
        configure_local()
    from api.shared.db import DB
    import redis
    db = DB()
    try:
        if not db.single("select exists(select 1 from migrations where name='global_domain_throttles')"):
            raise ValueError('Deploy the global_domain_throttles database migration first')
        records = list(db.execute('select id,cid,data from companies'))
        admins = {cid for cid, _, data in records if data.get('admin') is True}
        companies = {cid: (cid if cid in admins else owner) for cid, owner, _ in records}
        if any(owner not in admins for owner in companies.values()):
            raise ValueError('Account has no administering account; review ownership first')
        customer_rules = db.single("select count(*) from domainthrottles where cid<>all(%s)", list(admins))
        if customer_rules:
            raise ValueError('Customer-owned domain rules remain; finish the database migration first')
    finally:
        db.close()
    rdb = redis.Redis(host=os.environ['redis_host'], port=int(os.environ['redis_port']),
                      password=os.environ.get('redis_pass') or None)
    rows = inventory(rdb, companies)
    totals = Counter()
    for row in rows:
        totals[row['period']] += row['amount']
    result = {'mode': 'apply' if args.apply else 'preview', 'legacy_counters': len(rows),
              'receiving_domains': len({(r['owner'], r['domain']) for r in rows}),
              'legacy_usage_by_period': dict(totals), 'customer_owned_rules_remaining': customer_rules,
              'note': 'Surviving local-time buckets carried conservatively into current UTC buckets. Only previously tracked domain usage is available.'}
    if args.apply:
        result.update(transfer(rdb, rows))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
