# Automation layout and click-history acceptance — 12 November 2026

## Complex deletion layout

Released source `8e2892c344414cbc1cc2608835d8bc90619e5982`, release `1.20261112.163507.07bd9e2408bd`, activated at 16:43:20 UTC; workflow completed at 16:44:07 UTC.

Reproduced both reported deletions in the user's complex 28-step automation. Pending-removal annotations occupied the same flex row as the remaining draft subtree and stole width from it. The canonical nodes and branch targets were correct; the visible layout was wrong. Annotation cards now occupy centered rows with connectors above and below, while the draft path retains its full width. All warning information sits in the card; the redundant external heading is removed.

Deleted duration/calendar waits with an authoritative zero live-contact count omit the pending-removal warning. Occupied waits and unavailable/malformed counts retain it. Other node types and publication safety checks retain their existing behaviour.

An anonymized fixture preserves the exact complex topology. Automated regression checks cover every node deletion, condition branch choices, repeated deletion, insertion, movement, canonical edges, widths, annotation ordering and exactly-once rendering. Final focused checks passed 72 tests; server full frontend passed 836 tests in 72 suites, alongside its backend/deployment/runtime gates.

Connected Chrome verified both unsaved deletions against the deployed application: the following root condition and nested role condition retained their connector alignment, and neither zero-contact wait left a warning. An owned paused local fixture with three synthetic waiting contacts verified occupied root/nested warning cards, both connectors, empty-wait suppression, Fit to view and Go-to navigation. The first local connector implementation used a Fragment unsupported by React 15; browser/tests caught it, and the final compatible keyed-child implementation passed.

No Save, Publish, Pause/Resume, email-edit autosave or contact operation was performed on the user's production automation. The initial reproduction's full saved-document hash matched before/after. The user independently continued editing/saving during the work; final live tests used a fresh baseline, which again matched after the unsaved tests and closing the test tab. These comparisons do not conflate the user's own changes with agent actions.

Public HTTPS verification passed all 25 runtime asset digest/MIME checks and missing-static 404 behaviour. Server release probes recorded 59 samples with zero failures. The independent workstation recorded 49 samples with one timeout (HTTP status 000); uninterrupted availability from that vantage is not claimed. Previous recovery assets and hashes were retained; no migration, database replacement or queue purge occurred. Actual rollback was not exercised.

## Campaign and automation click history

Candidate source `ed0d697fc119eca176177c5ae6c3fa6796ac0527` adds **Has clicked a link in any email** and **Hasn't clicked a link in any email** to automation IF conditions, plus **Email Link Activity** in segments. Optional periods include any time, 7/28 days, 3/6/12 months and custom days/months. Months are calendar months ending at evaluation; the cutoff is inclusive. Campaigns and automation emails across journeys/enrolments are included. Transactional mail, opens and untracked links are excluded. The older current-enrolment automation click condition retains its meaning.

Future verified marketing clicks atomically advance reserved latest-click metadata, including repeat clicks on an already counted link. Existing unique-click records and counters are unchanged. Profile/feed writes cannot spoof or clear this metadata, and it is hidden from the contact-data API. Invalid periods or malformed private history fail evaluation instead of being classified as inactivity. No migration, startup rewrite or historical backfill was added. The user explicitly accepts the older-repeat-history limitation and intends to use this feature for new contacts.

### Executed checks

- Local Docker focused backend: 49 tests passed.
- Local Docker impacted backend: 891 tests passed, with disposable PostgreSQL/Redis, real setup and migrations. Coverage includes actual automation execution, public tracking redirects, campaign repeat clicks, transactional exclusion, account/contact isolation, malformed history, lookback boundaries, publication, segment contacts, legacy audience callers, consent/exit enforcement and the earlier wait/footer regressions.
- Full frontend: 840 tests in 73 suites passed, including shared controls, custom input, optional-period removal, invalid loaded values, modal cancel/save/reload and actual SegmentEditor state.
- Dependency verification found zero parse or broken-import errors; its impacted tests were included. `git diff --check` passed.

The running dev API was tested over HTTP using an existing valid Login-owned administrator session impersonating the synthetic fixture account and its confirmed log-only delivery route. One automation email was rendered and stored in Debug Email Logs, with recipient, subject, automation, enrolment and send-step identity independently reconciled. Connected Chrome displayed that actual logged message and its verification link.

The debug backend intentionally retains provider substitution placeholders. For the redirect check, the link from that actual logged body was resolved using an owned local provider receipt; no SMTP/provider delivery occurred. Two real `/api/track` redirects refreshed latest activity while leaving exactly one unique click. Positive and negative segment contacts API calls selected the expected active/inactive fixtures. A real IF → unsubscribe execution retained the clicked contact and unsubscribed only the disposable inactive contact, verified independently in unsubscribe records. Both manual test automations were left paused. No production consent was changed.

The real campaign selector and audience encoder were also exercised through the dev application using these saved segments and synchronous calculation tasks. The active segment produced one eligible recipient. The inactive segment matched the already-unsubscribed fixture but correctly reported it unavailable, with zero eligible recipients. Both campaign records remained drafts with zero send-log entries; no start/send endpoint was invoked.

Connected local Chrome verified the saved 28-day condition, custom zero disabling Save, valid three-month save and hard-refresh persistence. The segment editor saved a three-month rule, and its real contact view showed exactly the clicked fixture. Network reload showed 15 HTTP requests with 200/304 and the normal development websocket 101; no failed HTTP request. The existing SockJS unload permissions-policy warning appeared; no application exception was observed.

Production inventory before rollout contained zero new automation or segment rules. New rule kinds are adopted only after all API/worker roles switch. Existing documents and queue contracts remain compatible; rollback after adoption must hold affected new rules before reverting to code that does not understand them. Existing optional contact metadata itself is safe for old code to ignore.

## Final release and production Chrome

Source `ed0d697fc119eca176177c5ae6c3fa6796ac0527`, release `1.20261112.165550.463df8c72f82`, activated at **17:06:53 UTC**, completed at **17:07:16 UTC**. Independent active-runtime readback confirmed the exact source. All API/worker roles completed handover before any new rule was saved.

The server exact-image gates passed its 760-test main backend selection, additional transactional/deployment/routine/maintenance/runtime checks, and all **840 frontend tests in 73 suites**. These are separate from the local 891-test impacted backend run. Immutable assets were staged and verified by the guarded workflow before producer resumption. Independent post-activation public HTTPS verification again passed **25 runtime assets**, exact HTML/manifest, MIME/digests, editor/index assets and missing-static **404** behaviour.

Automatic approval review rejected the attempted no-backup command because the user's waiver covered UI-only changes and this added feature affects backend behaviour. That command did not execute. The safer standard release completed with an online recovery copy, independent restore check and verified encrypted pCloud snapshot `2cc054b282cd18ab71f135efefe086086bf92a1a8d8ddbf0d763766bd0800e43`. No database was replaced, migration run or queue purged. Database/files/queue captures have separate times; later writes and external deliveries require reconciliation before any manual data recovery. No automatic data restore, job replay or actual application rollback was exercised. Immediate fallback source `8e2892c344414cbc1cc2608835d8bc90619e5982` and its static assets were retained.

Production connected Chrome created a dedicated empty draft through the normal form. After a hard refresh of the deployed frontend, both new conditions appeared in the condition menu. Saved a **hasn't clicked / last 28 days** condition through Save step and page Save, chose **Stay in draft**, and verified it survived refresh. Independent database readback confirmed the exact condition, unpublished state and **zero enrolments**. Both branches terminate; the fixture has no unsubscribe or send action.

An owned empty-list segment fixture was created only after role handover. Chrome navigated through People → Segments, changed the rule from positive to **hasn't clicked / last 3 months**, saved through the real form, reopened it and refreshed. The exact condition/window and zero count were independently read back. The empty list contains no contacts. No working customer automation, existing segment or contact consent was modified by these acceptance saves.

The refreshed production console contained **zero messages**. A fresh Network capture showed **19 requests**, all 200/304. Chrome Issues also flagged duplicate `operator` IDs in the existing global/list-membership selectors, plus missing-label/autocomplete recommendations. The affected selectors were inspected in Elements and verified against the unchanged baseline source; the new click controls have their own IDs. These pre-existing form-autofill/accessibility issues remain outside this feature. The native address-entry control sometimes navigated to an earlier route; application links and hard refresh supplied the completed journeys. An earlier inaccessible fixture route returned 403 and was not treated as a passing result.

Availability: the server public-HTTPS release monitor recorded **35 samples, zero failures**. The workstation monitor, spanning backup preparation and activation, recorded **173 samples with five timeouts (status 000)**. The clean browser request capture and server monitor do not erase those independent workstation failures; uninterrupted availability is not claimed.

Server receipts: `/root/edcom-git/routine-runs/ed0d697fc119eca176177c5ae6c3fa6796ac0527`, the candidate's `.build/git-control`, exact-baseline review under `/root/edcom-git/release-reviews`, and supporting diagnostics under `/root/edcom-git/diagnostics`. Private raw bodies, credentials and tracking tokens remain outside Git and screenshots.

Earlier editor/footer/wait evidence is in [editor-waits-and-footer-acceptance-2026-11-12.md](editor-waits-and-footer-acceptance-2026-11-12.md).
