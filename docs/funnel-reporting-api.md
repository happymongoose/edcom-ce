# Read-only automation reply reporting

Added for the Beacon members Scorecard funnel dashboard. Deployed 18 November 2026: commit 5a1514561c926ef93a0f5e985c67854a05e818f2, version 1.20261118.152903.477b64a534ba.

GET /api/reporting/automations returns own-customer automation IDs and names. At most 500 are returned; complete=false indicates that the discovery result was truncated.

GET /api/reporting/automation-replies accepts:
- automation_ids: 1–25 opaque IDs, separated by commas/whitespace; duplicates are removed without changing case.
- start/end: timezone-qualified ISO timestamps, start inclusive and end exclusive, at most 367 days apart.

Response:
- complete=true only after all requested IDs were verified within the authenticated customer's account.
- echoed start/end and verified automations [{id,name}].
- replying_contacts: distinct contact IDs across all selected sequences.
- reply_messages: total qualifying recorded replies in the interval.

Both routes use existing authentication and allow the customer's API key via check_noadmin(api=True). Administrator impersonation is rejected. Unknown/foreign IDs fail closed; no contacts, reply bodies, email addresses or forwarding contents are returned.

The aggregate joins automation_replies to automation_reply_routes on both cid and route ID, then filters customer, selected automation IDs, qualifying=true, message_kind=automation and receipt timestamps. It excludes broadcast routes. It does not call reply ingestion, forwarding, sending, enrolment or contact mutation paths.

No migrations: existing reply tables and indexes are used. Existing limited diagnostic history feeds are not an acceptable substitute for this aggregate.

Verification: six tests passed, including PostgreSQL temporary-table acceptance for multiple replies/automations per person, boundaries, cross-customer route-ID collisions, automated/non-qualifying replies and broadcast exclusion. No persistent customer data was changed. See test/test_funnel_reporting.py.

Run unit tests in the project's Docker environment with the test directory mounted and PYTHONPATH including / and /test. The PostgreSQL fixture is opt-in with FUNNEL_REPORTING_PG_FIXTURE=1 and refuses any database hostname except the local Compose service database; it creates/drops only pg_temp tables.

Production gates: release this addition normally, validate the actual customer's API-key scope, reconcile a fixed period against durable replies, and verify tracking coverage. Counts represent replies recorded by EDCOM and cannot recover past replies that were never tracked. No production deployment, workflow publish or real send was performed for these endpoints.


## Deployed acceptance, 18 November 2026

The combined release passed 89 frontend suites / 943 tests, server backend/tooling/runtime gates and 64 supplemental exact-baked-image reporting/segment regressions. A missing private callback module in the initial supplemental harness was corrected; the complete rerun passed. An encrypted production recovery backup was independently restore-checked and verified in the existing pCloud account before activation. Guarded worker/scheduler handover completed; no migration, database replacement, queue purge or automatic data restore occurred.

Beacon API-key acceptance found exactly the three intended selected follow-up IDs/names. For 11-17 November, the API returned 3 replying contacts and 3 qualifying messages; a separate read-only query matched durable records. Unauthenticated discovery returned 401 and an unknown ID returned 404. All nine published send steps across the three sequences require reply tracking, have live email definitions and use the enabled reply connection; none are Postmark-excluded. This does not reconstruct historical replies that were never recorded. No email editor was opened or automation published for coverage checks.

Chrome hard-refresh acceptance covered impersonated customer segments, exact automation/legacy choices, four conditions, target reset on scope change, reload discarding unsaved acceptance edits and exit to administration. Database readback confirmed the original fixture still has two rules. Fresh admin reload: 0/19 requests outside 200/304 and zero console messages. Actual End automation and real sending were not exercised.

Server activation probe recorded 62 checks with zero failures. The independent workstation two-second probe retained 112 transport failures in 789 samples, including failures before activation; uninterrupted workstation availability is not claimed. Guarded retention preserved the active release, previous release and protected recovery data; free space was 108.6 GB before / 105.9 GB after, below the preferred 150 GB target.

Private server evidence: /root/edcom-git/diagnostics/funnel-engagement-5a1514561c926ef93a0f5e985c67854a05e818f2/ and /root/edcom-git/routine-runs/5a1514561c926ef93a0f5e985c67854a05e818f2/state.json. The deployed commit is retained locally on release/scorecard-reporting-20261118. The original working branch/index were left untouched after automatic review rejected their update; do not mistake those unchanged local edits for an undeployed server.
