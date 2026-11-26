# Existing-contact tag API

26 November 2026. Deployed and accepted in production in combined release `1.20261126.180609.c8671063e8ba`, commit `9ce2fe00784f2da6a34c2d2e02f925548388a7f3`.

The owner asked to include the existing local changes after checking their original purpose. The 25 November Members conversation and current `app/Services/EdcomContactTag.php` confirm the contract: scorecard completion must not import or resubscribe a missing contact. The previous lookup followed by import-capable `/feed` could recreate a contact deleted between requests. Members now calls `POST /api/contactdata/{email}/tags` with the stored integer `contact_id` and either `tags` or `removetags`, then independently reads the contact back. The EDCOM endpoint must be deployed before the corresponding Members change. This release does not deploy Members.

The new endpoint validates a bounded, nonempty tag delta, scopes the lookup to the authenticated customer, locks and checks the contact identity in the same transaction as the existing tag helper, and rejects absent/replaced contacts with 404/409. It accepts no import, profile, membership or consent fields. Existing tag webhook/automation semantics remain in the shared helper. OpenAPI documentation and focused unit tests accompany the endpoint. There are no schema migrations.

Because the added endpoint writes database data, the combined deployment used the normal guarded release with an encrypted recovery backup and independent restore verification. The initial display-only attempt used its separately authorised no-backup path but stopped before activation; neither change was live until the combined release passed.

## Local Docker verification

`UI_TEST_MODULES='test_existing_contact_tags test_existing_contact_tags_api test_contact_status test_automation_exit_enforcement test_list_feed test_tag_remove' sh dev/run_ui_backend_tests.sh` passed **58 tests**, with one intentionally skipped legacy Unix-socket PostgreSQL fixture. The new API suite exercises PostgreSQL in the supported disposable project environment and does not skip its locking checks.

The new six-test API suite covers:

- Actual POST route, response/cache headers, API-key authentication matching the Members caller, and independent GET/tag readback.
- Add/remove/idempotent tagging while preserving complete contact profile, membership and consent/suppression records.
- Missing/replaced identity rejection with no contact import.
- A separate database connection attempting deletion while the real endpoint/helper holds the row lock; deletion times out and the correct existing contact receives the tag.
- Real helper writes followed by an injected failure; the transaction rolls back the tag and preserves protected state.
- Unauthenticated/admin denial and rejection of resubscribe/profile/list fields.

Test fixtures use synthetic invalid-domain addresses, disposable database/cache/API containers and mocked webhook dispatch. No live contacts or messages were touched. Log: `/private/tmp/edcom-contact-tags-final2-20261126.log`.

Initial test runs exposed a test expectation that omitted the global middleware's additional `no-cache` header, and one command named a nonexistent legacy test module. The final run uses the actual HTTP header contract and existing regression modules; both initial logs were retained. No application assertions were disabled.

## Exact candidate and public acceptance

The extra safety suite also ran against the server's baked `app-20261126-180609-c8671063e8ba` test image, without an API-source bind mount: 58 passed, one legacy fixture skipped. Results: `/root/edcom-git/checkouts/9ce2fe00784f2da6a34c2d2e02f925548388a7f3/.build/contact-tags-exact.ZnXXVq/results.log`. A further local vexp-dependent run including image-upload security passed 33 tests with the same single intentional legacy skip. Standard exact-candidate backend/deployment checks, runtime checks and the 977-test frontend suite passed.

After deployment, a public HTTPS API check used disposable records in existing owned test account `FSBC6VUYrpEJSypf2CsEJB`. Preconditions confirmed customer automation processing disabled, no active legacy funnels and no webhooks. A temporary API identity, invalid-domain contact, list membership and unique tags were used. No real contact or message was involved.

Verified through the actual public endpoint with API-key authentication:

- Missing contact: 404, with independent SQL confirmation that no contact was imported.
- Add tag: 200 and exact contact identity; independent public GET confirmed the added tag and retained existing tag.
- Full contact profile, list membership and unsubscribe-log records remained byte-for-byte equivalent on independent database readback.
- Duplicate add remained idempotent; stale contact ID returned 409; a resubscribe field returned 400.
- Remove tag: 200 with independent GET confirming only the original tag remained.
- Deleted fixture: 404 and independent confirmation that it was not recreated.

Cleanup removed the temporary contact/list/API identity/tag metadata and test-only trigger records, restored the previous webhook cache values, and confirmed the original disabled company record was unchanged. Public result: `/private/tmp/edcom-contact-tags-public-result-20261126.log`. Real sends: zero. The corresponding Members rollout and its live scorecard journey were not performed by this EDCOM release.

## Recovery, availability and storage

The production API label confirms exact commit `9ce2fe00784f2da6a34c2d2e02f925548388a7f3`. The release completed at 18:18:17 UTC with no migration, database replacement or queue purge. The server's activation monitor had zero failures in 35 samples. The workstation's longer backup/deployment probe had five status-000 failures in 190 samples; these are not promoted to proof of a server outage or hidden as uninterrupted availability.

The backup's `MANIFEST.json` confirms database restore verification, Redis snapshot verification, and file/image archive verification. `ENCRYPTED-RECEIPT.json` and `PCLOUD-STATE.json` confirm `encrypted_backup_verified` at 18:17:34 UTC, manifest SHA-256 `3d9ce4ebbd04c5f40ece444e63e0a403c014c10b54d55b352b7f71d9f3e99175`. Automatic data restoration remains disabled. Recovery assets and failed-attempt receipts were retained.

Safe release cleanup reported 82.6 GB free before the first build, 78.0 GB before the combined activation, and 79.3 GB afterwards. The preferred 150 GB reserve remains unmet: the inventory retained protected live data, recovery payloads, the active release and immediate fallback. The combined release cleanup retired two obsolete checkouts across its before/after phases, removed seven obsolete containers and eight images. No general Docker prune or recovery-payload deletion was used. The next normal `edcom-host-health.service` run after cleanup completed successfully at 18:22:58 UTC (exit status zero).

Browser and exact public-asset acceptance for the UI component are recorded in `automation-reply-path-display-acceptance-2026-11-26.md`. Main workstation release log: `/private/tmp/edcom-combined-release-20261126.log`.
