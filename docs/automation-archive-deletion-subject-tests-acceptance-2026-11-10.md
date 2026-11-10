# Automation archive, deletion and subject-test changes — 10 November 2026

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
- Final complete backend, immutable asset rehearsal, local browser persistence and production acceptance: pending at preparation time. Append final evidence after execution.

## Compatibility and recovery review

No migration, transport contract, queue shape or storage format change. Archive flags and restart provenance are additive JSON fields. Archived published journeys are paused using the existing representation, so older workers remain stopped. A rollback's older list UI may display archived journeys as paused; avoid manually resuming them until restored. Existing subject assignments keep their original experiment/variant identities; new experiments use the existing collecting/archived states. New API routes and optional list filters are additive. Hashed frontend assets must be staged and retained alongside fallback assets before activation; retain the immediate previous release and verified encrypted backup.
