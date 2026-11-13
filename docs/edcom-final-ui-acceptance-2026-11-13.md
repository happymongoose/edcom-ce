# Final UI acceptance — 13 November 2026

Status: deployed as `80f62f0f9b74539e3c1dd91e14c53f5256299096`, with local/live Chrome acceptance within the explicit coverage below.

## Changes

Follow `edcom-ui-redesign-proposal-2026-11-08.md`: 8px between labels/controls and help text, 16px between fields, 24px between sections. Linked reply automations now use searchable additions and individual Remove buttons, with wrapping names and keyboard support. Saved IDs and unavailable references are preserved. Removing the final automatic entry trigger leaves Manual entry; saving does not pause or publish. Publication applies the entry change while existing contacts continue. The automation list shows account-scoped distinct active contacts using the Activity summary's waiting/running/paused statuses.

The actual Chrome sweep also exposed and corrected: omitted LoadSave initial data crashing forms with query parameters; shared field/card spacing; duration number/unit separation; action buttons touching tables; overflowing DMARC, connection and email-details containers; long automation names forcing actions outside the list; the header reset action touching its next label; and unsent broadcasts displaying a fabricated current start time. Unsent broadcasts now say Not started.

## Automated evidence

- Final exact-source complete frontend suite: 79 suites / 861 tests passed.
- Focused final layout checks: seven suites / 55 tests passed.
- Isolated Docker backend: 267 checks across archive, enrolments, triggers, pause and CRUD. A strengthened seven-test archive run additionally checks cross-account active counts with a positive control. Counts overlap.
- The new entry regression preserves a waiting enrolment, due time and published status after removing the last automatic trigger. Count regressions cover admission, waiting, pause and completion, exclude deleted contacts and isolate accounts.
- vexp still points to Beacon rather than EDCOM; its results are not used as EDCOM verification.

## Real Chrome coverage

All 129 route patterns in the current AppliedRoute inventory were visited through native Chrome, including customer, administrator and public forms. A 130-entry private ledger includes an additional workspace report route; top/lower screenshots and expanded-state captures are retained privately under `/private/tmp/edcom-chrome-spacing-20261113/`. The default window was about 1013 by 773 pixels. These are real Chrome observations, not a claim that every possible populated state was exercised.

Expanded checks include all frontend configuration tabs, server Connect MTA, daily/hourly data tables, long warm-up rows, customer recovery/connection settings, contact details, broadcast audience/review/settings controls and email details, plus automation settings and used/unused email sections. Five public account forms were inspected without submitting credential changes. The login route signs out the session; subsequent admin checks used the existing owner-authorised normal administrator login. No extra administrator was created.

The linked picker was searched and operated with keyboard addition/removal, saved and refreshed. An owned long automation name wrapped without collision with Remove. Native Chrome's iPhone SE device preview at 375 by 667 verified entry/action separation and reply controls, long selected names, customer cards, DMARC width and missing-route recovery. A separate extension viewport command failed to resize the native page and is expressly excluded from responsive evidence.

For the entry/count browser check, only an owned local automation with Wait and Exit nodes was published. Its existing owned contact remained waiting after switching automatic entry to Manual and publishing revision 2. Chrome showed Currently enrolled = 1 and matching Activity/contact detail, confirmed independently against the application/database. No email nodes or real recipient sends were involved. Other picker fixtures remained unpublished. Temporary long-name selection was removed and saved; the original linked selection was restored.

After the ESET-related reboot, the existing local frontend container was restarted; Docker/API state and normal browser session recovered. Final desktop and 375px entry/reply spacing were rechecked. The Chrome console exposed the LoadSave exception, which was fixed and the route recovered. Development HMR unload-policy and iframe document.domain warnings remain; they are distinguished from production acceptance.

## Limits and unresolved findings

- Local server-policy edit and server statistics have no configured server/policy fixture: only their error/recovery states were inspected. No sending infrastructure was invented for screenshots.
- Local BeeFree authentication returned 403, so its recovery state was inspected; its external editor canvas is not certified by this sweep.
- The local backup broker is absent and deliverability monitoring is unconfigured: disabled/information states were checked, not operational populated states. The admin log was empty.
- All routes were checked at the default window; mobile checks were targeted. Every modal, role/impersonation variation and possible data state is not claimed. Existing historical security/impersonation evidence remains separate.
- Connected-tab snapshots/navigation fail with a timeout-options error. Native Chrome recovered the actual layout checks; no extension-derived console/network completeness is claimed.
- Production browser/static acceptance and owned fixture archival are recorded below after execution.

## Release and recovery

The first uploaded candidate `26cef5afe76a64c81829c07c40125c76aa1392c0` was refused before building because the server was below its 12 GiB reserve. Candidate `ba29484d58143896596a380e4df1551a7eb5c20b` subsequently passed server build checks but was not activated; the final sweep adds corrections after it. Failed receipts remain retained.

Only inventoried, unmounted, regenerable old Trivy scanner caches were removed to restore build headroom. Source, release assets/images, backups and recovery receipts were retained. Cleanup inventories are under the server diagnostics directory.

The final candidate changes no schema, startup, queue or message format. Its only backend change is the read-only account-scoped automation list aggregate. Supported no-backup release is appropriate after exact-baseline compatibility review; immutable assets, rollback retention, health and live-browser gates still apply. The private roadmap remains ignored and is not uploaded.

## New roadmap request

The automation-email Markdown export is tracked in private roadmap section 5 and separately in `automation-email-export-acceptance-2026-11-13.md`; it follows this UI release.


## Completed UI release

Server-owned activation completed on 13 November at 09:15:59 UTC, version `1.20261113.090833.db8464eafd82`; phase complete at 09:16:19 UTC. Exact server frontend regression passed 79 suites / 861 tests. Isolated migrated-runtime compatibility passed. No migration, database replacement, queue purge or live email test was performed by this presentation/count release.

Public post-activation verification matched all 25 runtime assets by status, MIME and digest and confirmed missing-static 404 behavior. All 21 previous runtime static assets remained publicly available with their original digests. Asset staging and collision rejection preceded switching; this receipt records the explicit public verification after activation. Live Chrome hard refresh showed current enrolment counts, full linked automation names, correct saved reply destination and working autocomplete filtering. The refreshed automation page made 19 requests, all 200/304, and its Console showed zero messages. This is bounded page-load evidence; it does not imply every possible request/state is certified.

Server availability probe: 33 samples, zero failures. Independent Mac probe: 25 samples, three two-second timeouts (HTTP 000). The causes were not established; zero downtime from every vantage is not claimed. The existing Original automation was observed archived at 09:05 UTC; this pass did not restore, publish or otherwise change it.

Six owned local picker/count fixtures were archived through the application lifecycle, retaining history and pausing the owned waiting enrolment. The private roadmap and five unrelated untracked documents remain untouched by Git uploads.


The subsequent export release `76b5fc8747e7eca46b162846775f42c970be6dd4` includes these UI changes and is now live. Exact server frontend suite: 80 / 871. Active and archived export controls were checked in native Chrome; final live Original download and unchanged production state passed. See `automation-email-export-acceptance-2026-11-13.md` for the final release, pre/post asset checks, availability probes and remaining format/coverage limits.
