# Contact signup and import investigation, 26 November 2026

Production application release checked: `9ce2fe00784f2da6a34c2d2e02f925548388a7f3`.

## Missing Scorecard contact

Read-only checks of the owner's reported test account found no live EDCOM contact in the authoritative company contact table. Live learn.beacon submissions 156 and 157 (19:21:47 and 19:22:34 UTC) both saved `eligible=true`, `subscribed=true`, and a consent timestamp. Account/access succeeded; the resource email was accepted into the queue (the owner reports receiving it).

Both marketing decisions were `resource_only / handover_marker_retained`. The handover record still has EDCOM ownership dated 5 November, even though the EDCOM contact has since been deleted. This prevents a new `/feed` request. This incident therefore does not originate in the newly added existing-contact tag endpoint or the import exception below.

Members live/local baseline files matched before editing:

- `app/Services/LeadMagnetHandover/LegacyBridge.php`: `f8b7d7a1ddbe59da081659d911aee666d4d7f63232197a1c570e14f1bfc399ad`.
- `app/Services/LeadMagnetEdcom.php`: `827344574c81c1150f3cf80eb4cef92b0115819033e50c1ef1281bb9f96e0df3`.

The retained marker protects against old jobs recreating migrated/deleted contacts. The Members correction permits a newly saved modern opt-in (within five minutes of submission creation, with consent later than the ownership marker) to pass through the existing claim, consent validation, provider reconciliation and verified activation path when EDCOM confirms absence. Older jobs, legacy writers, declined/superseded consent, uncertain handovers and unavailable providers remain blocked. It never clears the historical ownership record or bypasses suppression checks.

At the owner's request, identity checks first use `users.edcom_contact_id`. The new read-only `/api/contacts/by-id/{contact_id}` EDCOM route looks only in the authenticated company's contact table. A linked ID under a different email prevents duplicate creation when the member changed their login email; matching ID/email preserves normal reconsent handling. A deleted ID plus a contact at the new email is held as an identity conflict. Only the endpoint's explicit absent-identity error counts as deletion; an unsupported endpoint or malformed response stays unavailable. No automatic email change, identity reassignment or consent change occurs.

Deploy EDCOM before Members. The current submissions have already recorded their original resource-only decision; they are not automatically replayed. No production signup retry or duplicate resource email is part of acceptance.

## Contacts page import warning

The live Subscribers list has `processing_error = Importing data failed: name 'hashlimit' is not defined`; the company's current hash limit is 2. `api/shared/contacts.py::recalculate_hashlimit` sets `desired_hashlimit` but uses the undefined old variable `hashlimit` in the branch and seven index definitions. This raises during import completion whenever an older account needs its hash limit upgraded.

Local correction consistently uses `desired_hashlimit`. The regression test reproduced NameError before the fix and passes afterward, covering an older account, missing metadata, a single-bucket cap and already-current/larger limits. An actual disposable PostgreSQL fixture upgraded 2 to 128, independently verified all seven index definitions and metadata, and verified all fixture tables/metadata disappeared after transaction rollback. No sends occurred.

This is a local fix only. No deployment, production reindex, import replay or status clearing was performed. The existing failed import's data/statistics need reconciliation before any retry; the error does not prove the preceding contact writes rolled back.

## Local validation

- EDCOM affected backend regression run: 251 passed, one pre-existing legacy fixture skipped; disposable PostgreSQL/cache with provider sends isolated.
- Automation UI regression run: 651 tests passed, including the separately requested explanatory-copy removal.
- Contact identity API coverage includes authentication, invalid IDs, changed email, deleted contact, no-store caching and identical numeric IDs in different tenant tables.
- Focused Members bridge run: 78 passed / 1824 assertions. A broader combined attempt exceeded PHP's default 128 MB test-runner limit; the final combined run uses 512 MB. No production PHP configuration was changed.
- Syntax/import review and scoped `git diff --check` passed. Final release and live acceptance evidence will be recorded after deployment.
