# Reply opt-outs, contact journeys and editable email imports

## Scope and release state

Implementation covers roadmap sections 6–8. Production baseline was independently verified as `76b5fc8747e7eca46b162846775f42c970be6dd4`. This checkpoint is local acceptance; deployment, actual burner replies, public exact-asset checks and live browser checks remain open until the release evidence below is completed. No migration was added. Use the normal backed-up release because the new functions can mutate drafts and subscription eligibility.

The private `docs/edcom-roadmap.md` remains ignored and is not a release artifact. Five unrelated untracked UI/deliverability documents were left untouched.

## Implemented behaviour

Clear opt-out requests use the existing durable account-wide marketing unsubscribe path before ordinary reply tags, gifts or hand-offs. They are recorded without storing raw bodies, are not forwarded, and become eligible for immediate targeted IMAP deletion after successful handling. Automatic replies, quoted footers and contradictory/ambiguous requests are excluded from automatic unsubscribe. Ordinary/review correspondence keeps normal forwarding and configured reply actions.

When an account's central reply connection is enabled, newly sent Velocity automation and broadcast emails capture replies by default. Postmark and explicitly disabled/unconfigured accounts keep their existing treatment. Capturing a reply does not automatically enable tags, branching or automation exits. Native broadcasts use a distinct stable per-contact reply route in their actual MessagePack audience; reserved incoming fields cannot replace it.

Contact inspection links to a dedicated read-only published journey. It shows current position, revision, bounded chronological runs, recorded decisions, waits, sender acceptance/provider delivery state and explicit hand-offs. Loops remain references. Advancing executes one supported step and pauses that contact at its destination; resuming is separate. Concurrent/stale controls and held/claimed/suppressed contacts are guarded. Global automation resume preserves these deliberate individual pauses. Loop and duplicate-send defences remain enabled.

Single-step is unavailable for tag/list mutations, cross-automation enrolment/removal and ntfy notifications. Those actions can trigger separate work or need their own delivery boundary; the viewer explains the limitation. Historical runs keep recorded labels/revisions; the graph represents the current effective published workflow, not an invented past graph.

`Export editable text` creates version 1 Markdown with labelled text fences and preserved design data. `Import edited text` shows one overwrite warning, saves drafts atomically and preserves unsaved workflow changes in the window. A new automation receives copies, not workflow/history. Reimports map to the same copies. Omitted emails remain intact; stale edits, active experiment variant changes and malformed files are rejected. Imported experiment setup is inactive and contains no historical results. The earlier review-report export remains available; use the editable export for imports.

Unchanged raw/WYSIWYG/legacy/BeeFree definitions round-trip exactly. Copy edits update both editable and send representations. Legacy ranges use Draft.js's documented-in-source Unicode character convention, verified against installed encode/decode functions. Ambiguous BeeFree/legacy mappings fail with a clear instruction to use the original editor. Uploaded content is bounded before parsing and excluded from raw request-body logs. Preserved design data must not be manually edited.

## Automated evidence

- Combined relevant isolated Docker backend suite: **354 passed**. Covers the parser, opt-out precedence, durable suppression, replies, journey guards, execution/exit/pause regressions, full-definition/rendered-email equality, stale files, account isolation, inactive subject setup, active variant immutability, concurrent imports and injected mid-batch rollback, upload limits and request logging.
- Full frontend checkpoint: **82 suites / 884 tests passed**. Final viewer delivery-state and responsive-preview refinements have additional focused checks; retain their actual results in the release record.
- Actual native broadcast audience encoder: **23 reply tests passed**, including distinct default reply aliases, preserved From, resolved personalisation and reserved-field replacement in the real transfer bucket. Its HTTP transport is mocked here; real wire acceptance remains a separate burner gate.
- Guarded send boundaries: **8 journey tests passed**, including two distinct email steps, duplicate request replay and competing manual send requests. External delivery is mocked in this isolated test.
- `git diff --check` passed. vexp points at the Beacon checkout and reported no changed files; this is not EDCOM verification evidence. The EDCOM Docker suites are authoritative.

## Actual local Chrome and persisted readback

A named synthetic customer uses a log-only route and has automatic processing disabled. Local workers/scheduler are paused during acceptance; production scheduling was not changed.

Chrome downloaded the real editable file, opened its native file picker, displayed the warning with Cancel focused, imported into a new empty automation and refreshed five emails. Independent database and rendered-HTML comparisons confirmed all five definitions/renderings were identical before copy edits; the workflow and enrolment counts remained zero. A second run used a genuine bundled BeeFree design and valid legacy column/range metadata. Edited subjects/preheader/text were applied to four formats, with one unchanged email. Independent readback confirmed exact intended definitions, unchanged source emails and all original link/image destinations and sender/reply settings. An invalid-version upload showed a clear error; cancelling left the saved emails intact.

The HTML and WYSIWYG editors displayed the edited text, preserved link and valid local image. The legacy editor showed the correct bold text, emoji and complete linked `dear friend` range plus the edited button. Its old-version fixture followed the editor's existing normal version-upgrade path on opening. BeeFree's preserved responsive HTML preview displayed its new text. Local `/api/beefreeauth` returned 403 because this dev configuration has no builder authentication; no production secret was copied locally. The actual builder remains a live acceptance gate. An observed mobile-preview clipping issue was corrected by keeping BeeFree's full responsive document in the existing script-disabled sandbox rather than adding a fixed-width legacy table.

The read-only journey rendered one wait and one loop reference, centred its actual position and exposed no edit/publish/drag controls. Chrome ran wait-start, wait-completion/skip and one Go to action separately; each paused at the expected boundary and recorded one chronological row. Explicit resume returned the contact to normal readiness. A return-link routing error found by this check was corrected to `/contacts/editcontact`; final Chrome readback remains required after recompilation.

## DMARC audit checkpoint

The real inbox contains 164 retained messages and every one has a receipt; UID validity/cursor match and none are beyond the cursor. Sixteen sampled messages exactly match stored parsed reports. A separate XML projection of four reports independently matched source rows, counts, periods and historical policy. The account has 179 deduplicated reports, covering 30,036 reported messages (29,729 aligned by at least one reported identity check); these are receiver claims, not unique delivery or Inbox-placement counts.

Two distinct reports contain empty source IPs and are correctly rejected; their copies arrive through both IMAP and managed reception. No fabricated IP was substituted. Managed collection is caught up and its scheduled heartbeat advanced naturally. Current DMARC/SPF and active 2048-bit DKIM checks pass; retained legacy-selector warnings remain visible. Chrome confirmed recent totals, check times, duplicate/overlap guidance and the 33-row Google source detail. No DNS, keys, handover settings, mail flags or retention policy were changed, and no DMARC message was deleted. A further normal scheduled IMAP cycle is still to be observed.

## Release headroom and recovery

The server initially had 9.6 GiB available. Four specifically inventoried obsolete, unmounted regenerable Trivy caches were removed, after excluding the active/immediate fallback releases and all container mount references. Source, images, backups and recovery metadata were retained. Available space became approximately 16 GiB. The private cleanup receipt is `/root/edcom-git/diagnostics/roadmap-scan-cache-cleanup-20261113.json`.

## Outstanding release gates

- Exact candidate build and compatibility review; full encrypted backup and independent recovery verification.
- Stage candidate static assets into masked mounts, preserving rollback hashes; pre/post public status/MIME/digest and missing-asset 404 checks.
- Actual live burner automation and broadcast replies: clear unsubscribe, opt-out spelling, ordinary/negated reply, automatic exclusion, no opt-out forwarding, expected normal forwarding, durable account suppression and immediate selective central deletion. Include a guarded real one-step send boundary.
- Actual live BeeFree editor, import/journey UI, responsive spacing and final contact return link; distinguish accepted sends from received/recorded provider evidence.
- Observe normal IMAP scheduled collection, finish the DMARC reconciliation and update the private roadmap/final report.
- Clean up only owned test work, leave production producers healthy, then stop the task-owned sleep assertion and put the Mac to sleep.
