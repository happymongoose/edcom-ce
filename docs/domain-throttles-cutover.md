# Shared domain throttle cutover

Domain rules now belong to the administering account. The database migration
moves existing customer rules to that account and retains `legacy_customer_id`.
They no longer exist in customer scope. Multiple applicable rules use the
strictest limit, with the existing exact-domain precedence over wildcard rules.
Review the promoted rules in Administration → Domain throttles.

The one-time counter transfer is manual and is not run during deployment.
After the new release is fully active and old workers have retired, run on the
application server:

```sh
api_container=$(python3 -c 'import json; print(json.load(open("/root/edcom-git/routine-current.json"))["roles"]["api"])')
docker exec "$api_container" python /scripts/migrate_domain_throttle_counters.py
docker exec "$api_container" python /scripts/migrate_domain_throttle_counters.py --apply
```

The first command previews totals without changing anything. `--apply` sums the
surviving legacy per-customer/per-route receiving-domain counters into the new
shared counters. It adds to usage already counted by the new release. Each
source transfer, durable receipt and removal of the old domain key is atomic.
Concurrent/repeated execution cannot count the same source twice. An interrupted
run can be resumed using the same command. A recreated imported source causes a
failure requiring investigation of a remaining old writer. Receipts remain in
Redis under `domain-throttle:v2:legacy-import:<admin-id>`.

Only domain usage previously tracked by a configured domain limit is available;
account totals cannot reconstruct missing receiving-domain history. Legacy
counters have local clock slots and sliding expiry, without event timestamps.
All surviving slots are conservatively carried into the current UTC bucket,
which can temporarily count more than the precise new window. Minute/hour
buckets reset at UTC boundaries; daily usage resets at 07:00 UTC. Expired
sources are skipped. The summary distinguishes minute, hour and day totals:
these are different views of usage and must not be added together.

The transfer never resets shared counters, account sending limits, account
usage, billing credits, queues or contact data. Old customer domain-rule rows
must already have been moved by the release migration; otherwise it refuses.
Transactional email retains its existing domain-cap bypass.

Verification: real Redis tests cover additive transfer, multiple accounts/routes,
overlapping legacy slots, preserved new usage/account counters, concurrent
reruns, expired sources, recreated sources, invalid values, independent admins,
and UTC window boundaries. Local CLI preview and the combined engagement,
throttle and reporting regression suites pass. These fixtures send no email.
