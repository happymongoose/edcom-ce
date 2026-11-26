# Existing-contact tag API

26 November 2026. Prepared for the explicitly authorised follow-on deployment; production acceptance pending.

The owner asked to include the existing local changes after checking their original purpose. The 25 November Members conversation and current `app/Services/EdcomContactTag.php` confirm the contract: scorecard completion must not import or resubscribe a missing contact. The previous lookup followed by import-capable `/feed` could recreate a contact deleted between requests. Members now calls `POST /api/contactdata/{email}/tags` with the stored integer `contact_id` and either `tags` or `removetags`, then independently reads the contact back. The EDCOM endpoint must be deployed before the corresponding Members change. This release does not deploy Members.

The new endpoint validates a bounded, nonempty tag delta, scopes the lookup to the authenticated customer, locks and checks the contact identity in the same transaction as the existing tag helper, and rejects absent/replaced contacts with 404/409. It accepts no import, profile, membership or consent fields. Existing tag webhook/automation semantics remain in the shared helper. OpenAPI documentation and focused unit tests accompany the endpoint. There are no schema migrations.

Because the added endpoint writes database data, this follow-on uses the normal guarded release with an encrypted recovery backup and independent restore verification. The preceding display-only release uses its separately authorised no-backup path.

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
