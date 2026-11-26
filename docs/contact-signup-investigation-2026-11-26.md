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

The preceding contact writes had committed before the index error. Replaying the import was therefore unnecessary.

## Local validation

- EDCOM affected backend regression run: 251 passed, one pre-existing legacy fixture skipped; disposable PostgreSQL/cache with provider sends isolated.
- Automation UI regression run: 651 tests passed, including the separately requested explanatory-copy removal.
- Contact identity API coverage includes authentication, invalid IDs, changed email, deleted contact, no-store caching and identical numeric IDs in different tenant tables.
- Focused Members bridge run: 78 passed / 1824 assertions. A broader combined attempt exceeded PHP's default 128 MB test-runner limit; the final combined run uses 512 MB. No production PHP configuration was changed.
- Syntax/import review and scoped `git diff --check` passed. Final release and live acceptance evidence will be recorded after deployment.

## Deployment and live acceptance

EDCOM commit `64dcd82c0cd4184a4d4a817c570caa786011ba53`, version `1.20261126.194654.1f0cdb41c828`, was built and published through Git and the guarded routine release. Its exact-image checks, 96 frontend suites / 977 tests, runtime layout and worker routing checks passed. Eleven additional tests exercised the new contact identity/import behavior against the baked image on a private disposable server network.

The initial server gate stopped on an outdated private deployment fixture after the earlier backup-pruning hook addition. The fixture was corrected without weakening assertions; all 72 tests passed, including post-activation pruning order and safe cleanup failure. The failed attempt and original private tools were preserved. The application source remained the same pinned commit for the successful rebuild.

Encrypted pCloud snapshot `2412f101d40f30e8478bd46639f39a8c0ef211fa86bfb142f9ea012c13da362a` was verified at 19:58:23 UTC, manifest SHA256 `04fc83d3ddcf89d417b2eb77d3b871f86a233cf0f44f9f6fe7bd71a663a08197`. Database restore, files, queue and image recovery gates passed. Activation ran no migrations, purged no queues and replaced no database. Automatic local-backup pruning subsequently reclaimed one redundant capture, removed no cloud snapshots and left build caches unchanged; final free space was approximately 129.1 GB, below the preferred 150 GB target because protected assets were retained.

At 20:00 UTC, the repaired production reindex completed at 128 buckets with all seven indexes. The scoped metadata reconciliation corrected Subscribers from 85 to 86 contacts and 54 to 55 domains, retaining 15 unsubscribed. Contact, list-membership, tag and suppression records had identical fingerprints within the transaction. No import or email was replayed. The first maintenance CLI attempt used legacy connection settings and failed before any writes; the successful attempt used `migration_runtime.configure_local`, exactly as the deployed API does. Receipt: `/root/edcom-git/operations/contact-import-reconciliation-20261126-attempt2.jsonl`.

Members commit `306436d49955f4b2242f8181b7b385507a905bd8` was pushed to the existing live `main` post-receive publish hook after EDCOM's new endpoint was verified over public HTTPS with the real Members API key. The two live runtime file hashes matched the tested files. Members scheduling was paused, workers drained gracefully and the publish ran in a brief maintenance window. Its scheduler and unrelated cron entries were restored exactly; its server-generated font cache was preserved byte-for-byte. There were no pending migrations. The deployed gateway then verified an existing identity against an independently obtained database hash, a missing identity's explicit 404 contract, and the reported account's original absence. No acceptance email was resent.

The owner performed a fresh real signup after deployment. Submission 158 at 20:05:40 UTC saved eligible/newsletter consent, recorded `edcom_handover_verified` and persisted EDCOM contact ID `1437`. The owner confirmed success, then explicitly confirmed deleting the contact again; the later absent-ID readback is expected. It was left deleted.

Chrome hard refresh independently showed Subscribers with 71 active / 86 total / 15 unsubscribed / 55 domains and no import warning. Direct navigation to the live MAT-leader automation showed the removed grey paragraph and the expected reply path; its jump control worked and Save/Publish remained disabled. Draft/published configuration fingerprints before and after matched. The console contained zero messages. The owner subsequently identified the pre-existing clipped border and duplicate insertion controls, which are being corrected in the next UI candidate; this release does not claim those layout defects resolved. The direct browser attachment remained unavailable because the desktop tool requires a network policy; native connected Chrome was used.
