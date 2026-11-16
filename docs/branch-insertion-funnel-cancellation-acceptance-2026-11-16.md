# Branch insertion, Go to tracing and funnel cancellation acceptance

Date: 16 November 2026. Status: implemented and tested locally; not deployed.

## Editor behaviour

Inserting If conditions or a traffic split above an existing continuation requires an explicit branch choice. If nodes use Yes/No; traffic splits use Path A/B/C as configured. The existing nodes retain their IDs, content and connections on the chosen path; other paths receive independent endings. Delete requires a separate confirmation showing the affected steps. Traversal terminates on cycles and preserves shared nodes reachable from another path. Changing a three-path split to two paths requires reassignment when the continuation was on Path C. Cancelling makes no change.

Go to/reference cards have solid borders and use “Go to step …” wording. Hover, focus or selecting the reference body traces the connection to its canonical destination; Escape clears it. The path arrow itself remains dashed for readability.

## Investigation and changes

Read-only production inspection found Family First in the legacy funnels implementation, not the modern automation engine. Its live configuration differs from the requested description: `family_first_nurture` is the entry tag; the first message adds `family_first`; the last message removes `family_first_nurture`; `ff_unengaged` is an exit tag. No live configuration was changed. Cancellation follows the actual configured entry tag, so the members application removing both Family First tags cancels this configured funnel. The members removal/readback/deletion integration was inspected without modification.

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

Rollout remains outstanding. This change requires the additive database migration, API/worker restart and coordinated Velocity update. Preserve existing participation and queued identities; do not backfill or replay queues. No live-send acceptance was attempted because this task explicitly requires fake delivery and no production contact changes. Live Family First tag meanings need owner review if they should match the originally described semantics; the implementation does not silently rename them.
