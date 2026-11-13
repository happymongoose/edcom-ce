# Final UI acceptance — 13 November 2026

Status: implementation and regression checks in progress; real Chrome acceptance and live release pending.

## Scope and reference

Follow `edcom-ui-redesign-proposal-2026-11-08.md`: 8px within groups, 16px between fields, 24px between sections. Replace the native linked-automation multiple select with searchable additions and individually removable selections. Allow removal of the final automatic entry trigger and show active enrolment counts in the list.

## Evidence so far

- Final frontend regression passed 79 suites / 859 tests, including rendered last-trigger removal without pause/publication and the active count column.
- Isolated Docker backend checks passed 267 tests across archive, enrolments, triggers, pause and CRUD. New checks cover preserving the waiting contact and published status after changing automatic entry to Manual, and active count changes across admission, wait, pause and completion, with account isolation.
- The requested all-route Chrome spacing sweep is not complete. Chrome rendered the live Original automation Settings, then the local Customers page. Its native Actions menu became inaccessible, followed by unavailable native page content/screenshots. Rebinding/resetting and a fresh connected Chrome tab did not recover page control. The connected provider reports a timeout-options error on navigation, snapshots and screenshots. These observations do not certify the changed picker or spacing.
- Only local owned unpublished picker fixtures were created. No live contacts, sending settings, campaigns or automation entry triggers were altered by this pass.

## Open acceptance

- Chrome: picker search/add/remove, keyboard operation, draft save and refreshed readback.
- Chrome: removal of the final automatic entry trigger, existing journey continuing, current enrolment column.
- Chrome: all exact routes, long-page lower sections, expanded settings, menus, validation and responsive spacing; record actual checked coverage instead of reusing historical screenshots.
- Exact-candidate build/static gates, deployment and public acceptance.
- Archive the three owned local picker fixtures after browser checks.
- Put the Mac to sleep after completion.

The first uploaded candidate `26cef5afe76a64c81829c07c40125c76aa1392c0` was refused before building because the server had less than the required 12 GiB reserve. No activation occurred. A strengthened active-status cross-account regression also passed in the isolated seven-test archive suite.
