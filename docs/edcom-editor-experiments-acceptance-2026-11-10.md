# Editor experiments implementation and acceptance

Final application source `fc5908575095cbdd7e57b7a128e4eb64ade80008` is deployed. Live editor and owned-mail acceptance completed; see [final live acceptance](edcom-ui-live-acceptance-2026-11-10.md) for current evidence, recovery and documented limits. Earlier pending gates below are historical checkpoints superseded by that final record.

## Implemented behaviour

- Classic link dialogs have optional comma-separated tags to add/remove on click. Rules are immutable for each compiled tracked link. Later edits get a new link identity. Actions do not run on save, preview or open. Contact ownership, sender ownership, automation recipient identity and sent state are validated. Consent is unchanged. Ordinary links retain their existing protocol and identity format.
- Split traffic supports two or three distinct immediate paths. Every visit draws independently with equal probability. Re-entry can choose the same path again. A durable choice protects retries of one step; advancing clears it. This is random allocation, not a quota or sticky contact assignment.
- Both any-email click conditions inspect recorded clicks in the contact's current enrolment only. Earlier enrolments, other automations/accounts/contacts and opens alone are excluded.

## Executed evidence

All application tests run in EDCOM Docker. Destructive cases use isolated disposable PostgreSQL/cache services and private temporary buckets.

| Check | Observed result |
| --- | --- |
| Complete backend/security suite | Final release checkpoint: **2,937 passed**, 5 warnings, 165.48 seconds. Private log `/private/tmp/edcom-experiments-backend-release.log`. |
| Final focused backend features | 18 passed, including fresh random outcomes, same-path re-entry, concurrency, stale claims, transaction rollback, corrupted choice, positive/negative click conditions, opens-only control, immutable link rules, invalid metadata, recipient/provider denial, Native duplicates, transactional canonicalisation, and provider click tagging/untagging for both funnel messages and bulk broadcasts. |
| Actual Native binary with real EDCOM HTTP/database | Real selector/audience encoder and `/send-lists`; received MIME; delivered tracking URL clicked twice; tags independently read back; 3 sent admissions, 1 blocked admission, no unexplained feedback batches; independently verified DKIM; unsubscribe, control recipient and process restart passed. No public egress. Private receipt `/private/tmp/edcom-link-actions-native.json`. |
| Classic editor in Docker Chromium | Actual Summernote Lite dialog, insertion, one-command undo/redo, autosave, hard reload, editing/removing actions, overlap validation and visible action footer at 1440/768/390 passed. No page errors. |
| Connected Chrome | Administrator selected the owned local fixture and entered impersonation; classic link dialog/readback inspected. Changed split from 2 to 3, saved step, explicitly saved draft, stayed in draft, hard refreshed, independently observed all 3 paths and used Fit to view. No publication or real mail sent. |
| Frontend suite | Final complete run: **705 passed across 62 suites**, 109.943 seconds. The earlier stale option-count expectation was corrected to assert both new choices. Includes condition dialog save/readback and unique label association. |
| Automation browser journeys | At 1440/768/390: three-path configuration, intended responsive rendering, changing to two paths, explicit page save, independent authenticated API readback and hard reload passed. Both any-email condition options render; changing to the negative condition persists with no individual email binding. No page errors. |
| Four editor contexts | Actual classic link dialog, adding/removing metadata, normal save actions, independent authenticated readback and reload passed for broadcasts, funnel messages, automation drafts and transactional templates. Inactive/unpublished local fixtures only; no browser send actions. |
| Four Native delivery identities | `dev/run_link_actions_matrix.sh` passed bulk, funnel, automation and transactional cases in separate disposable environments. Each verifies add/remove after a received MIME link click, duplicates, signed unsubscribe, exact sender attribution and independent transport counters. Automation engagement is checked in `automation_email_events` and satisfies both new conditions correctly; transactional totals are reconciled in `txnstats`. Campaign/message and transactional unique clicks are 1, total clicks 2. Automation engagement does not increment campaign click counters. |

The browser checks exposed and repaired a clipped link-dialog footer, a resize override of an explicitly selected graph view, duplicate condition field IDs which associated labels with the wrong select, and a clipped desktop condition name. Phone workflows intentionally use the list editor below the graph's supported width. Screenshot review covers the actual intended mode, not a hidden graph.

The final local immutable image is `edcom-ui-local:20261110-final10`, ID `sha256:14a800137a19ae123fe07ceda97410ce00ca2c070b419c732cd4d419aac034bc`, at `http://localhost:13001`. Before and after activation, exact HTTPS digest/MIME checks verified 25 candidate runtime assets and 20 fallback runtime assets, with missing static paths returning 404. Previous hashed assets were preserved. The runtime uses UID/GID 101, a read-only root and all capabilities dropped.

A fresh independently seeded log-only customer passed all 15 critical browser checks and 20 same-document navigation circuits against this exact image, with zero console errors. The network log contains 14 navigation/unmount cancellations and the deliberately malformed security image blocked by Chromium ORB. Image-library cancellation follows its explicit unmount abort logic. These are recorded as observed requests, not reported as zero failed requests. Private report: `/private/tmp/edcom-final10-isolated-regression/report.json`.

Connected Chrome additionally changed, saved and reloaded links in all four editor contexts, displaying their saved add/remove values. Transactional Save and Close, a separate authenticated API readback, and fresh Chrome navigation all confirmed exactly `transactional clicked, chrome checked` and `transactional pending`. Shared clipboard interference was resolved using direct address-field entry. The Chrome extension's tab-navigation API remains unavailable; native Chrome controls provided the actual acceptance. Exiting impersonation returned cleanly to administration.

All three existing owned burner mailboxes were reachable through read-only IMAP with verified TLS 1.3 on 10 November. Credentials came from the existing ignored private testing document and were not printed, committed or included in screenshots. External delivery of the new feature candidate remains a separate pending gate.

## Remaining release gates

Review final PNGs, build and check an immutable candidate, complete owned burner acceptance, commit/upload the exact source, run server checks, make a fresh encrypted pCloud backup and independently restore it, activate through guarded maintenance, verify public assets and browser journeys, then record recovery/runtime evidence and sleep the Mac. Historical results above do not establish those pending gates.

Do not commit raw mailbox messages, session credentials, signed tracking URLs or backup credentials. Preserve failed attempts and previous recovery assets.

## Live acceptance follow-up, 10 November

Candidate `a69b6d5efdd3c743ff773b47ec0ca8b36f06431d` activated through guarded maintenance, with a fresh 844,911,306-byte stopped checkpoint, independent PostgreSQL restore and encrypted pCloud restore/readback. All roles, scheduler, public assets and the next installed-topology discovery passed. Connected Chrome confirmed the corrected Customers header and date control and actual customer impersonation. Twelve uniquely tagged owned burner messages (three per email identity) arrived in Inbox, independently parsed with verified public-DNS DKIM covering both one-click headers, exact recipients/subjects and unchanged mailbox flags.

Live concurrent clicking exposed missing total-click/heatmap fields in editor revision exclusions. The fix excludes derived counters, preserves incoming counters against stale full-form payloads and returns the final funnel revision after link-map recomputation. A focused disposable-Docker regression checkpoint passed **25 tests**, including two successive funnel saves, feedback arriving while editing and retained stale-writer denial. Final full backend/server checks and a further guarded activation remain pending.

Private acceptance-fixture failures are retained separately: initial sends stopped before transport because nested legacy fixture transactions rolled back routing; invalid fixture tags were corrected after zero-admission checks. The first received-mail helper expected literal tracking types, while actual application bodies correctly use word-based types; MIME inspection reconciled the actual format. A later tracked-click run hit a TCP connection timeout after six bulk clicks and one funnel click. Durable by-ID counters were read independently before continuing. These failed attempts are not counted as completed acceptance.

## Final outcome

The complete final backend checkpoint passed **2,938 tests**. The final server image passed 25 focused regressions, all 705 frontend tests and preserved-runtime compatibility. All four classic editors passed connected-Chrome save/reopen/readback; the corrected funnel saved after actual incoming feedback and retained its click totals. Eighteen owned deliveries passed independent received MIME/DKIM, 37 tracked redirects, tag/condition readback, exact delivery/feedback/account statistics and restored burner safety state. Final public assets, exact installed roles/topology, scheduler/queues and independently restored encrypted pCloud recovery passed. The final live record explicitly retains source-map/legacy form diagnostics and vendor/coverage limits. No arbitrary 100-percent guarantee is inferred.
