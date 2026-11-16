# Branch insertion, Go to tracing and funnel cancellation acceptance

Date: 16 November 2026. Status: all editor and funnel-cancellation changes deployed in application commit `7fc732d`; coordinated Velocity update and migration accepted.

## Editor behaviour

Inserting If conditions or a traffic split above an existing continuation requires an explicit branch choice. If nodes use Yes/No; traffic splits use Path A/B/C as configured. The existing nodes retain their IDs, content and connections on the chosen path; other paths receive independent endings. Delete requires a separate confirmation showing the affected steps. Traversal terminates on cycles and preserves shared nodes reachable from another path. Changing a three-path split to two paths requires reassignment when the continuation was on Path C. Cancelling makes no change.

Go to/reference cards have solid borders and use “Go to step …” wording. Hover, focus or selecting the reference body traces the connection to its canonical destination; Escape clears it. The path arrow itself remains dashed for readability.

## Investigation and changes

Read-only production inspection found Family First in the legacy funnels implementation, not the modern automation engine. The owner confirmed during deployment that this live configuration is correct: `family_first_nurture` is the entry tag; the first message adds `family_first`; the last message removes `family_first_nurture`; `ff_unengaged` is an exit tag. No live configuration was changed. Cancellation follows the actual configured entry tag, so the members application removing both Family First tags cancels this configured funnel. The members removal/readback/deletion integration was inspected without modification.

Confirmed defects before changes:

- Removing an entry tag did not cancel legacy queued work.
- Deleting a contact did not cancel the funnel queue, and funnel-specific delivery admission did not reject missing profiles.
- Old callbacks and prepared batches were identified by message/address, allowing cancelled work to interact with a fresh run.
- A worker retired an ID range rather than the exact selected queue rows, risking consumption of a fresh re-enrolment.

The additive `add_funnel_participations` migration introduces current run identities, cancellation state and immutable per-batch recipient/queue bindings. Entry-tag removal and deletion cancel only matching funnel work. Fresh explicit entry starts one run; repeated entry requests do not duplicate it. Workers bind the exact queue items selected before preparation, recheck eligibility at handoff, and retire only those selected items. Cancelled or old receipts cannot advance or complete a fresh run, apply completion tags or apply late engagement tags. Normal completion remains completion, including genuine pre-migration runs. Independent subscriptions and broadcasts retain their own identity, including cross-table message-ID collisions.

Native admission checks membership immediately before transport and treats cancellation as terminal. Direct-provider handoff uses the same recipient lock and fresh eligibility check. Ambiguous handoffs remain reserved, without automatic resubmission. A cancelled run does not unsubscribe the contact globally.

## Executed verification

- 520 backend tests passed in a disposable PostgreSQL/Redis environment on an internal Docker network: lifecycle, real legacy worker/audience encoding, delivery admission/receipts, automation publication/execution/triggers, retained suppression, contact/list/tag deletion and fixed-address notifications/provider regressions.
- 924 frontend tests passed across 85 suites, including explicit branch assignment, confirmed deletion, shared/cyclic paths, reassignment after changing branch count, Go to mouse/focus tracing and publication contact protection.
- Velocity fake HTTP/SMTP transport/admission tests passed, including cancellation producing no SMTP MAIL FROM and no retry. Modules were fetched separately; the actual tests ran with Docker network disabled.
- Real Chrome on localhost: inserted If above a wait chain, chose No, saved/reloaded and independently read back unchanged original IDs/content/connections. Inserted a traffic split, chose Delete, verified Save stayed disabled until separate confirmation, then saved and read back removal of exactly the owned continuation. All checks used a dedicated zero-enrolment fixture.
- Real Chrome visually verified the solid “Go to step 2 - First wait (Wait)” shared-reference card and its trace to the highlighted destination. Network inspection found zero failed/non-success requests among 45 requests after reload. Console showed one webpack development bootstrap unload-permissions-policy violation; no application exception was observed.
- The owned browser fixture was archived through the normal API after checking zero enrolments. Its tab alone was closed; user tabs and drafts were preserved. Local producers remained stopped.
- The intended migration alone was applied and verified on the development database. Disposable test databases ran their full setup independently. Production was inspected read-only; no real messages, production contact mutations or production queue replay occurred.
- `git diff --check` passed. vexp verification returned a clean Beacon index rather than EDCOM changes and therefore supplied no applicable EDCOM evidence; actual Docker suites above are authoritative.

Test logs on the workstation: `/private/tmp/edcom-funnel-completion-final.log`, `/private/tmp/edcom-branch-release-final-frontend.log`, `/private/tmp/edcom-funnel-native-final.log`. Backend runner: `/private/tmp/edcom-funnel-backend.sh`.

## Delivery boundary and rollout

Cancellation cannot recall mail already accepted by an external provider. Native admission commits just before SMTP; cancellation after that permission can still allow the already admitted handoff. The tests deliberately model this race and verify its late receipt does not run progression or completion. Direct-provider cancellation serializes with handoff, so a cancellation that waits for an already active call cannot recall that accepted message either. API acceptance is not claimed as inbox delivery.

The coordinated funnel-cancellation rollout is complete; its additive migration, API/workers and Velocity update are accepted. See `docs/funnel-cancellation-deployment-2026-11-16.md` for current evidence. Preserve existing participation and queued identities; do not backfill or replay queues. No live-send acceptance was attempted because this task explicitly requires fake delivery and no production contact changes. The owner confirmed `family_first_nurture` is the correct Family First entry tag. No tag renaming is needed.


## Editor-only production release — 16 November 2026

The owner explicitly requested deployment without backup. The editor changes were isolated onto live-baseline commit `bbf5211`, excluding all pending funnel lifecycle backend, migration and Velocity changes. Live commit **4b624a2d6e6cf14663be8a21714a2589b0a55cf8**, version **1.20261116.144822.82e51d9abbbc**, activated at 14:55:12 UTC and completed handover at 14:56:09 UTC. The no-backup receipt records `explicit_backup_skip` and `backup_created: false`; migration_run, database_replaced and queue_purged are false. Existing recovery material and the immediate previous release were preserved.

Exact server gates passed: 796 main backend tests, additional transactional/deployment/runtime suites, and 924 frontend tests across 85 suites. All 14 expected live roles were running after handover. Independent public verification passed for 25 current runtime assets, exact HTML/manifest and missing-static 404 behaviour. The server public HTTPS monitor recorded 70 samples with zero failures. Workstation monitoring recorded 362 probes, including 12 HTTP-000 timeouts (individual probe duration up to three seconds); this does not establish uninterrupted workstation connectivity.

Chrome acceptance used a separate production review tab. A hard refresh loaded the new “Go to step …” terminology. The If insertion dialog showed required Yes/No/Delete options; the split dialog showed Path A/B/C/Delete after choosing three paths. Save remained disabled with no continuation choice. Dialogs were cancelled without saving or publishing, and the review tab alone was closed. The original user tab, including its unsaved draft changes, was preserved. Destructive confirmed-deletion and save/readback checks remain the owned localhost fixture acceptance described above, not a customer production mutation. No new production contacts or email sends were used. The original browser tab must save its desired draft changes and refresh to load the deployed UI; existing previously inserted branch layouts are not rewritten automatically.

Guarded cleanup retired one obsolete checkout, seven old runtime containers and four eligible images; active and immediate fallback plus protected recovery assets remain. Free space after cleanup was 125.2 GB, below the preferred 150 GB target. Exact private receipts: `/root/edcom-git/routine-runs/4b624a2d6e6cf14663be8a21714a2589b0a55cf8` and `/root/edcom-git/retention-receipts/1794840976538039702.json`. No pending backend code was activated.


## Coordinated rollout completed

The later owner-authorised release `7fc732d` deployed the funnel backend/migration and clean editor controls with the coordinated native update. The prior editor-only deployment below is historical. Complete current recovery, fake-delivery, live read-only Chrome and runtime evidence: `docs/funnel-cancellation-deployment-2026-11-16.md`. No Laravel/member code was modified or enabled.
