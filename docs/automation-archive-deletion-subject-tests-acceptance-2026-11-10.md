# Automation archive, deletion and subject-test changes — 10 November 2026

**Current status: deployed and accepted in connected Chrome.** Exact live commit `fdb9a4703377ce7edbcc679063ac84ae1c84e7f2`, version `1.20261110.165031.3ed38375e773`. Chrome is free; the Mac remains awake.

## Behaviour

- Automations with publication or enrolment history can be archived from Actions into a separate Archived tab. Archiving reuses the existing pause transition, preserves remaining waits and history, and blocks new admissions. Restoration leaves previously published journeys paused. Never-used drafts retain hard deletion.
- Both list and visual deletions repair incoming references. Ordinary actions reconnect to their successor. Removing an ending preserves a normal End boundary where another path would otherwise be joined accidentally. Explicit End steps can be removed visually, including an otherwise empty journey.
- Go to destinations and other saved paths appear as connected groups. Paths with no route from the entry are labelled unconnected. No downstream actions are silently discarded.
- Running subject tests allow saved body and preheader edits. Sender changes remain guarded. Restart test retains subject text, allocation, cap, duration and metric, creates a fresh cohort, archives the previous report and preserves committed/retry assignments. Restart uses the current experiment ID/version and an explicit confirmation.

## Diagnosis and boundaries

The live named SEMH testing draft stored 21 linear nodes with no Go to or condition nodes when inspected. Two unsaved middle/lower deletions removed the intended actions; reloading restored the original draft. The user's complete disconnected-state failure was not reproduced from that saved baseline. Source inspection did establish inconsistent list deletion, dangling-reference risk, restrictive ending deletion and individually rendered continuation cards. Regression fixtures cover those causes.

Do not save the original MAT leader email, which the owner is editing on another computer. Acceptance uses isolated synthetic/local fixtures and owned unpublished production copies. No real campaigns or automations are published, no messages are sent, and no customer consent is changed by acceptance.

## Executed checks

- Backend before subject-test extension: 2,950 passed.
- Focused subject-test restart, archive and publication coverage: 45 passed before allowing body edits as well as preheader edits.
- Final frontend: 66 suites, 732 tests passed. Covers legacy three-argument helper compatibility, incoming references, deletion through both views, final target/end removal, shared/loop/depth-limited paths, pending live-removal annotations, archive/filter/restore, and confirmation/save guards.
- `vexp.verify_done`: no parse errors or broken imports. Relevant dependents are covered by full backend/frontend suites; broad same-name `start` references outside these changes do not change caller contracts.
- Final complete backend, immutable asset rehearsal, local browser persistence and production acceptance are recorded below.

## Compatibility and recovery review

No migration, transport contract, queue shape or storage format change. Archive flags and restart provenance are additive JSON fields. Archived published journeys are paused using the existing representation, so older workers remain stopped. A rollback's older list UI may display archived journeys as paused; avoid manually resuming them until restored. Existing subject assignments keep their original experiment/variant identities; new experiments use the existing collecting/archived states. New API routes and optional list filters are additive. Hashed frontend assets must be staged and retained alongside fallback assets before activation; retain the immediate previous release and verified encrypted backup.

## Final local candidate evidence

Candidate `fdb9a4703377ce7edbcc679063ac84ae1c84e7f2`:

- Complete backend: **2,952 passed**, five warnings, 222.56 seconds; disposable isolated PostgreSQL/Redis and no real delivery.
- Complete frontend: **66 suites / 732 tests passed**, 102.623 seconds.
- Development and immutable browser runs both verified eight middle/lower deletions with exact surviving order, save/API readback/reload, removal of a referenced last action and its Go to/End, archive/list/direct-route/restore without publication, body/preheader edits during a collecting experiment, and restart with unchanged subject/allocation/settings and empty new statistics. Both reports contain zero page errors and zero failed requests.
- Immutable nginx image `sha256:b59f1c359225890b26a10d928e646b6b796fbfdee5ddb8d35023189c9ce26992`: 27 candidate and 27 fallback assets inventoried; 23 previous static files preserved. HTTPS verified 25 runtime assets and missing-static 404s for candidate and fallback before and after activation. Runtime user 101:101, read-only root, all capabilities dropped, native Linux shared volumes.
- Connected Chrome independently checked administrator direct-route denial, selected the exact synthetic customer, entered impersonation, archived through Actions and confirmation, observed Archived (1), opened the read-only direct route, restored to Draft/not published, and exited to administration. Normal archive screen rendering was visually inspected. No unrelated admin actions were submitted.
- Original live named testing draft was independently read as 21 nodes, zero enrolments/runs, seven emails before activation. Its owned unpublished clone `7doJTgcR2KQFgsraCRQDdh` is reserved for live acceptance. Original node digest: `667c50c5ffb7cef5b518c1f144175243`.

## Staged server checkpoint (historical)

The exact committed candidate was uploaded and reached `tested_build`, including isolated migrated-runtime compatibility. At that checkpoint the live baseline remained `de444b4caeb2bb0706fe177232b8af73e7601af2`; activation had not yet been submitted. Compatibility review is tied to the planner's baseline fingerprint, separate from that source commit.

Automatic approval review stopped the normal backup command before execution because authorization for encrypted production database/private-file export to configured pCloud storage was not explicit enough in this conversation. An explicit question was raised; activation remained blocked until approval arrived. That approval and the final deployment evidence follow.

The owned unpublished live copy has its own copied email `N65JfV8zsYetqjdAyuWN3v`, prepared with two clearly marked UI acceptance subjects and zero sends; its experiment says “Not started — waiting for first eligible send”. The original email was not saved. This fixture subsequently exercised the already-running-test upgrade path after activation.

## Backup authorization received

On 10 November 2026 the owner explicitly authorized continued upload of encrypted copies of the EDCOM production database and private files to the configured pCloud backup storage until that authorization is withdrawn. The earlier automatic-review block is resolved for this configured destination and payload. The normal backup was restarted with that authorization; activation still requires verified backup/restore receipts and an eligible release plan.

## Final deployed evidence

- Fresh online recovery capture independently restored; encrypted pCloud snapshot `a4a9ef54b534f7d48a852828329ffcdb07a60884a4a89d14c1b4d127e5a02ca4` independently verified at 17:03 UTC. Backup manifest SHA-256 `932210af701efe4c22c2c3f02247666dc8944119feb5d2b7b8e19ae2c26e4c18`. This remains separate-time database/files/queue capture, requiring reconciliation before any data restoration; automatic queue replay is prohibited.
- Release plan eligible with no findings, exact baseline fingerprint and compatibility review. Standard backed deployment finished `complete`; no migration, database replacement or queue purge. All 62 server/public-HTTPS availability probes succeeded, with zero failed requests.
- Routine deployment staged exact immutable assets before switching and verified them before resuming producers. Independent post-activation public HTTPS check passed for 25 runtime assets, exact HTML/manifest/MIME/digests and missing-static 404s. Previous hashed assets and immediate fallback retained.
- Connected live Chrome hard-refreshed the copied legacy email, saved a changed rich-text body and preheader during a collecting experiment, and received “All changes saved”. Independent database booleans verified both persisted in the email draft while exactly one experiment remained collecting. Native automation initially used an unreliable paste; direct keyboard input was used and the final saved synthetic text was independently checked.
- Restart created new experiment `E4YcNzpwSfyDMZbw7UVdak`, archived predecessor `35tK2XDcY7CHca88fR33jf`, retained both exact synthetic subjects, 50/50 allocation, 2,000 cap, 24 hours and CTR, and retained zero send assignments in both cohorts. The previous report remained available.
- In the live visual copy, deleted middle email step 11, lower wait step 17, final tag action and final email action. The lower path remained visibly connected and ended normally without a forced Go to. Explicit Save → Stay in draft → reload retained 17 steps. Original named testing automation retained all 21 nodes and exact digest `667c50c5ffb7cef5b518c1f144175243`.
- Live list inspection confirmed a published automation offers Archive and no Delete; that published automation was not changed. The owned draft was archived through its named confirmation, moved to Archived (1), opened read-only with 17 retained steps, restored to Draft/not published, reloaded, and returned through browser history. It was archived again after acceptance to avoid cluttering the working list.
- Chrome DevTools showed zero console messages. The final workflow reload captured 20 requests, all 200 or 304; filtering out those statuses left 0/20. DevTools was closed. Chrome was left on the Archived tab and handed back; no Mac sleep was requested or performed.
- Final independent readback: owned copy archived, 17 nodes, seven retained emails, zero enrolments/runs/publication; original testing draft unchanged, 21 nodes, seven emails, zero enrolments/runs/publication. No real messages were sent, no live customer journey was published or paused, and the owner's original email was never saved.

Published pause/wait/in-flight semantics and retry-assignment preservation were tested in isolated backend fixtures; acceptance did not mutate an actual running customer journey for those controls. Administrator/impersonation acceptance used the exact immutable local candidate; live journeys used the owner customer session. Evidence receipt is stored separately from the deployment journal at `routine-runs/fdb9a4703377ce7edbcc679063ac84ae1c84e7f2/owner-browser-acceptance.json`.
