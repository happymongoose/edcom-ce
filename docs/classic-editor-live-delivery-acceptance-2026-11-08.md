# Classic editor and live delivery acceptance — 8–9 November 2026

## Final acceptance — completed 9 November 2026

The deployed application is **de30417e2b5a9ec3bd5bd0b5829b677b45dc7fc2**. The final Native image is **sha256:3b84b1c0853562621f86469b1c0ab9b9c62a2e7e1211fe41bcc48c625fd39699**, from Go source **fdd8851d0bec8d006121fe1a77c747619f1b629c**. The immediate application fallback **3ec9094793097e4dd9f1fea936071ab5b402c082**, original Native installations, stopped previous containers, keys and recovery assets are preserved.

Normal producers, the exact reserved transactional/bulk worker pair and scheduling are running. Only the authorised owned copies and burner accounts were used for induced live sends and consent changes. **No UI redesign has been implemented**; the separate [redesign proposal](edcom-ui-redesign-proposal-2026-11-08.md) contains researched guidance and six embedded concept images.

### Delivered and verified

- The customer-scoped classic image library is the default insertion path, with search, tags, categories, Legacy images, upload deduplication and archive/restore. Existing published image URLs remain intact.
- Summernote and the structured classic builder retain usable formatting controls during long edits. Actual previous-document edit/save/reopen journeys preserved all 64 original paragraphs, deliberate spacing, image bytes and unsubscribe markup. The no-op saves were byte-identical.
- The legacy funnel routing-helper regression is fixed. Eight tests exercise the old caller contract and real selector/encoder; six fail against the old signature and all pass with the fix.
- Native personalised query values now preserve plus addresses, ampersands, percent signs and Unicode. Actual isolated SMTP-generated links and received-message redirects passed. Already-delivered malformed ambiguous links cannot be retroactively repaired.
- Native incoming SMTP encryption now works at cold start, before the planned settings synchronisation, as well as after settings updates.
- Beacon's prepared domains use the published **edcom20261108**, 2048-bit keys. Actual raw received messages verify cryptographically. Root SPF, ActiveCampaign and old published selectors were preserved.

The final monitoring audit also reconciled the inventory with both actual received-envelope domains and the active selector. The existing bounce-domain contract remains, alongside the observed root-domain envelope. The old receipt correctly became unknown after the selector change; a fresh read of the real post-upgrade Outlook message supplied correctly scoped receiver results, preserving its original date and Junk placement. The validator was not weakened and no additional mail or consent change was needed.

### Final automated checks

These are separate environments/test sets; their counts are not one combined suite.

| Check | Result |
| --- | --- |
| Final local full backend | 2,832 passed; 34 guarded skips |
| Exact baked backend | 2,568 passed; 6 skips; baked module paths/digests checked |
| Full frontend | 622 passed in 40 suites |
| Focused editor/library frontend | 51 passed |
| Private deployment/recovery controls | 291 passed; 2 optional skips |
| Native Go tests/subtests | 130 passed; no failures or named skips |
| Callback accounting/replay cases | 6 passed |
| Exact Native priority/restart rehearsal | 657 actual SMTP deliveries, including 17 transactional; no loss/duplicates |
| Controlled refusal rehearsal | 1,000 audience entries; 993 actual deliveries, 11 blocked admissions, 10 deliberate temporary SMTP refusals |
| Full campaign rehearsal | 70,000 audience entries; 69,300 campaign deliveries plus 3 controls, 701 blocked admissions, 7 deliberate temporary refusals; zero unknown outcomes or unexplained duplicates |
| Full campaign feedback | Fully reconciled; no pending records/batches |

Native transactional P95 was **0.807 seconds** in the isolated priority rehearsal. This is not API-to-inbox latency: the application's transactional dispatcher still runs once a minute. The live final negative request took about 39 seconds from injection to recorded suppression. Separate queues prevent campaign starvation but do not remove normal dispatcher/provider delays.

The first full cold-start load attempt timed out in its harness completion accounting, which counted rejected attempts alongside successful deliveries. That failed run is retained, not counted as passed. The corrected ledger distinguishes sent/rejected/unknown and conflicting callback replays. The exact-delivery, suppression, duplicate and database assertions remain. Controlled 451 refusals passed before the successful full run.

A scanner advisory, **GO-2026-5932**, remains recorded. It concerns x/crypto OpenPGP, which is absent from the final executable's dependency graph. An unqualified clean-scan claim is not made.

### Actual received messages, links and original content

All **61** expected compatibility deliveries arrived: 53 legacy deliveries, including sampled duplicates, and eight automation deliveries. They represent 57 distinct published original contents and 60 distinct copied email identities.

The final fresh IMAP readback verified exact recipients/subjects, unique deliveries, aligned 2048-bit DKIM, signed one-click headers, **843 original-text assertions** and **185 image occurrences** against expected bytes. Flags stayed unchanged. Dave received no test mail, Monty received no next automation message after withdrawal, and Phil's primary message remained unique after the final negative request.

All **124 body-link tokens and 61 header tokens** passed identity/MAC/send-ownership checks. All **63 actual received click links** passed again against the final Native handler and saved destinations. External destinations were not followed and unsubscribe actions were excluded from that click pass.

The final post-cold-start Phil smoke arrived exactly once and passed raw-message subject, recipient, personalised text, image-byte, native-IP, header-length and DKIM checks. The preceding sender smoke passed separately.

Read-only review rendered 67 original saved email records; actual Chrome review covered 58 Beacon views and two Growpoint views. Inactive Growpoint journeys were not activated. Six historical records without an owner row could not be exercised through a legitimate customer journey and were not assigned or deleted.

All **76 original configuration records** were checked after restoration: 67 complete hashes were unchanged; an independent pre-update restore proved the other nine Beacon records differed only in legitimate sending/engagement counters. Content and settings were preserved.

One existing Scorecard email says “clicking here” without a saved call-to-action destination. The received copy matches it. The intended URL still needs the owner; none was invented.

### Withdrawal and real frontend acceptance

Monty's actual received footer journey was completed in Chrome while an automation was waiting. GET preserved consent; confirmation set durable suppression and a withdrawal barrier, cancelled the wait and prevented the next email. Repeated footer/one-click requests and stale consent replays were idempotent; a later normal request was suppressed.

Chrome blocked the local file page prepared to stage Phil's final received link. That restriction was left intact. Phil's actual public HTTPS form and signed one-click header were tested directly: GET preserved consent, POST withdrew it, two repeated footer POSTs and three one-click POSTs left the barrier/identity/event count unchanged, and two stale consent replays could not resubscribe or restart the completed automation. One normal send request produced exactly one injection and one Suppressed outcome, without delivery. The immediate assertion ran before that asynchronous task completed; independent later readback verified the final result without resubmission.

All three original retained suppression states, empty route assignments and original automation flags were restored. Only known test tags were removed; unrelated properties/history stayed intact. Only four copied test journeys were paused.

Final Chrome checks also covered:

- Customers reload rendering normally, with owned volume **67**, contacts **3**, queues **0/0/0**, routes **None**. The authoritative API matched the exact displayed period; independent database readback confirmed empty routes.
- The customer reporting page showing collection stopped, no next scheduled check, disabled ineffective actions and exactly three owned synthetic reports: totals/passes **7/7, 5/3, 5/3**, independently matched through the API.
- Administrator deliverability and its normal Run checks now journey. The normal requested full run 3cfb9c4fc97b9d0f6b9cd6d506e6ca63 completed with 38 observations: both active 2048-bit keys, both envelope SPF contracts, incoming SMTP encryption and the actual received-message receipt passed. Earlier actual cron runs and the final heartbeat were verified separately; deliberately retained legacy-key/setup findings remain visible.

Earlier deployed traces recorded 37 same-origin customer-page requests without failed status or application console error; the corrected editor review trace recorded 49 requests with none outside 200/304. The extension's final tab helper was unreliable, so native Chrome controls were used. Final console/network collection through that helper was not repeated.

**Drag-to-create and narrow-screen acceptance remain unverified.** Saved blocks were seeded in the isolated structured-builder fixture after native drag automation could not insert them.

### Native activation, recovery and storage

The final candidate passed external **TLS 1.2 and 1.3 for both SMTP names before the planned settings push**, with public CA/SNI validation and the expected fingerprint. SMTP AUTH was not advertised. Authoritative settings were then pushed normally, without a send or forcestart.

Real ACME staging renewal left serving bytes unchanged. The actual hardened renewal service passed against the final versioned installation; its timer is enabled/active and renewal does not restart Native. DKIM/token keys match the preserved installation. The original management configuration/hash is restored and the temporary ingress rule is removed.

Encrypted, independently restored recovery evidence includes:

- Pre-application checkpoint **747ba96fdeb33455f9a1d5f251361ee18e74cf2ee6eeda274a6137c068b9eb8e**.
- Final candidate/toolkit **209170efa01515b13daeae06a6ca4f34c9490fdc05bdc4cfd39d9ea48aafa105**, including actual restored-image load, layer and executable verification.
- Full stopped preceding-Native checkpoint **e2a9b0b1c83b54a3470b61cb3d41449e6cc4e3866693e617cf8e70b446a305f5**, verified before activation.
- Final current application snapshot **d11216192f4d365f8c50651887d9aad2cfea9c79332edd1c1a8be0dc8bf97e60**, restored with all **187 table counts equal**, reporting spool integrity, image metadata/bytes, activated signing/private-key agreement and customer-bound mailbox-secret decryption. Wrong-customer decryption was rejected.

The first offline final probe lacked writable log storage and failed on import. Its failed evidence is retained, not counted as a completed restore. The corrected probes use bounded private log tmpfs, preserving read-only roots, dropped capabilities, network isolation and unchanged assertions.

Cleanup removed the obsolete third checkout, three regenerable source fixtures and the obsolete backup archive/metadata pair together. The current application-plus-managed-receiver cache, installed images, active/fallback source, original installations, customer data, logs, volumes and failed diagnostics remain. A real backup and independent restore after cache cleanup passed. Final free space is **over 150 GiB**, above 150 GiB.

No complete bare-metal host boot is claimed for this segment. Backup components have separate capture times; later writes/deliveries require reconciliation. Redis must never be automatically replayed. The old EDCOM installation's database is stale and is not automatic live failover.

### Remaining boundaries

- Genuine matching Beacon reports must arrive through the managed route before handover. Keep the original two-hour IMAP overlap; synthetic transport/report tests do not replace genuine arrival.
- The old published Beacon signing records remain monitored for transition review. Their warnings explain that new mail uses the verified 2048-bit selector. DNS retirement needs a separate owner decision; warnings were not hidden and no DNS record was removed.
- Spamhaus is deferred. SpamCop coverage is not Spamhaus coverage or Inbox-placement proof.
- Outlook received the authorised message in **Junk**, with Microsoft SPF/DKIM/DMARC pass. Graph-exported MIME failed offline DKIM body hashing; raw IMAP copies separately verified. No Outlook Inbox-placement or exact Graph wire-byte claim.
- Gmail's retained unsubscribed address was correctly suppressed; that was not bypassed for a fresh positive test.
- Provider enrolments, long-term placement/reputation evidence, optional AI configuration and the missing Scorecard URL need later resources/decisions.
- The UI redesign is for review. The acceptance limits above are explicit; not every historical scenario family is marked complete.

Private receipts/raw mail remain ignored and private. No credentials, raw bodies or signed token URLs are included here.


## Earlier checkpoints — historical

The dated notes below retain partial stages and failed attempts. Their in-progress statements and earlier test counts are superseded by the final acceptance above.

### Deployment checkpoint before final acceptance

EDCOM **de30417e2b5a9ec3bd5bd0b5829b677b45dc7fc2** is deployed. The image library, sticky classic-editor toolbar and legacy routing correction are active. The immediately preceding **3ec90947** installation remains the fallback. The encrypted pre-update checkpoint **747ba96fdeb33455f9a1d5f251361ee18e74cf2ee6eeda274a6137c068b9eb8e** was independently restored before activation. Public immutable-asset gates and normal producer/worker resumption passed.

The two prepared Beacon signing domains now use the published **edcom20261108**, 2048-bit keys. Native persisted key identities match the guarded activation plan. Actual received IMAP messages independently verify the signatures; Outlook's own authentication results also pass. Root SPF and ActiveCampaign configuration were not changed.

The expanded compatibility journey is deliberately still running. It uses copies of all 49 published nurture messages, the published welcome message, all seven Scorecard automation messages, three sampled nurture messages and a cancellation edge case: **61 expected real deliveries**, without editing original audiences, schedules or content. Results and completion will be recorded below after all normal scheduler/retry work finishes.

The failed early migration attempt described later is historical. It stopped safely before changes; the corrected preflight and explicit migration approval allowed the accepted release. Do not interpret that earlier attempt as the current production state.

### Implemented

- A customer-owned image library is the default image insertion dialog in the classic editor. Customers can search, filter by category/tag, rename, tag, archive and restore images, or upload a new image.
- Duplicate bytes reuse the existing physical image. Archived images remain available to previously sent emails. No bulk deletion or merging of visually similar signature files is performed.
- Existing locally hosted images are indexed in bounded batches from that customer's saved email documents into **Legacy images**. The importer does not expose another customer's files or enumerate the shared image bucket.
- The toolbar remains visible while the body of a long email scrolls.
- Read-only review also loads correctly when its page supplies no personalization fields.
- Both prepared Beacon 2048-bit DKIM keys were activated through DNS/drift/ownership guards and verified in actual received messages.

### Earlier candidate automated checks (historical)

- Full local backend: **2,835 passed, 23 guarded skips**.
- Final full frontend: **613 passed in 39 suites**.
- Final focused image-library/editor security tests after the browser-discovered correction: **27 passed**.
- Exact baked backend image: **2,560 passed, 6 skipped**; all imported API modules were independently asserted to come from the baked `/api` image, with source digests checked. This is a separate environment from the local run; counts are not combined.
- Hardened worker-policy rehearsal passed against the candidate image and actual production restrictions. Isolated services used disposable data and could not send externally.

### Actual Chrome journeys completed before deployment

An ordinary customer opened a previous long email with 64 numbered paragraphs, deliberate blank spacing, a signature and an unsubscribe link.

- Imported the two independently expected owned images, edited a signature's name/category/tags, searched and combined category/tag filters.
- Archived and restored the image; verified the archive did not remove its existing URL.
- Used the actual native file picker to upload that same PNG. The library reused its URL and preserved its metadata.
- Inserted an existing library image with alternative text and added separate paragraphs in two places. All 64 original paragraphs, document styling, body attributes and unsubscribe markup survived. The deliberate empty-paragraph count remained one.
- Saved, reopened and saved without edits. Independently persisted HTML was byte-identical on the no-op save.
- Scrolled to the end of the long email with its toolbar visible.
- Opened the read-only broadcast review and verified the saved content and disabled editing controls.
- Reproduced a genuine Summernote tooltip exception on the custom library button. The first candidate was stopped while waiting for browser approval, before maintenance. Giving that button an explicit connected tooltip container fixed the same real click.
- Recorded a fresh review-page Network trace: **49 requests, zero outside HTTP 200/304**. The exact filter text was independently read back. The editor sandbox intentionally blocks DevTools' optional DOMPurify source-map fetch under `connect-src 'none'`; its policy was not relaxed. Extension messaging errors are distinguished from application errors.

Private fixture evidence includes the saved HTML audit and digests. It contains synthetic data only. Live admin/customer journeys after activation and actual delivery tests are still required.

### Outlook

One normal transactional message reached the authorized Outlook test mailbox's **Junk** folder. Independent Graph readback preserved unread state and verified exact subject, recipient, Unicode, variables and reused image bytes. Microsoft recorded **SPF, DKIM and DMARC pass** with the new selector. Inbox placement is therefore not claimed.

Offline DKIM verification of Graph's exported MIME did not pass its body hash. This limitation is retained: [Microsoft documents that Outlook does not save messages in MIME format and Graph returns a MIME representation](https://learn.microsoft.com/en-us/graph/outlook-get-mime-message). The IMAP copies provide separate successful cryptographic verification of actual retrieved raw messages. This does not prove the exact wire bytes of the Outlook copy.

The read-only OAuth scopes remain User.Read/Mail.Read. No mailbox-write or sending scope was added.

### Remaining acceptance gates

1. Finish all normal scheduled compatibility deliveries, independently verify received bodies/images/headers, and reconcile admissions, feedback, recipient identity and statistics.
2. Finish received-link withdrawal/replay checks, then restore the owned test customer routes, flags and contact tags/status; pause only disposable copied journeys.
3. Repeat final live admin/customer browser checks and confirm original sequence configuration digests remain unchanged.
4. Capture and independently restore the accepted current application, native signing state and recovery toolkit. Reclaim only obsolete unmounted installation/build data to leave at least 150 GiB free; verify a real backup after cleanup.
5. The separately staged inbound SMTP TLS candidate must pass its own recovery and live activation gates before being described as deployed.
6. Genuine managed DMARC arrival still gates Beacon's handover. Its original two-hour IMAP connection remains enabled. Spamhaus is deferred; provider enrolments, long-term Inbox-placement evidence and optional AI configuration remain external gates.

### Deployment preflight correction

The standalone deployment tool now reads the applied migration inventory in a read-only transaction during staging and compares it with the candidate's known/approved migrations, before any maintenance stop. The original in-migration guard remains in place. Three new cases cover missing approval, explicitly approved pending work and unknown approvals; the focused deployment suite passed 68 tests. The failed activation journal and deliberate recovery evidence are retained.

The complete private deployment/recovery-tool suite passed **291 tests** after this correction. The tested guard is installed in the live operator toolkit; only `add_image_library` is explicitly approved for the next build. Previous tools/configuration are preserved.

### Structured classic builder acceptance checkpoint

The structured block builder is a separate editor from Summernote. Its image blocks, block backgrounds and email background now share the same customer image library through the established same-origin session client. Its selected Draft.js text toolbar is sticky; generated email markup excludes it.

The final frontend run after this integration passed **622 tests in 40 suites**; the focused editor/library set passed **51 tests**. The production build succeeded. In actual Chrome, an ordinary fixture customer opened a saved classic draft, selected its existing signature block, opened the library, reused the expected owned signature and saved per-email alternative text. A real keyboard text selection enabled formatting; after scrolling to paragraphs 30–64, the toolbar stayed visible and Bold affected the exact originally selected fifth paragraph. Separate paragraphs were inserted after the third and fiftieth originals.

Independent database readback retained all 64 originals, exactly two added nonempty blocks, the original image URL, actual 240 × 60 dimensions and saved alternative text. A real no-edit reopen/save left the persisted parts/body styling/HTML byte-identical (SHA-256 `101a7872a304fe968943651440941b954b71bec06b5fe17c099f93ffde9a7d82`). The normal form caught a missing synthetic sender address, switched to its details tab and saved after correction. The structured library opened/closed without an application console exception; Chrome extension messaging notices are separately identified.

Native drag automation could not insert blocks in the blank disposable canvas. The saved image/text blocks were therefore seeded directly in that isolated fixture before the editing journey; drag-to-create is not claimed as verified. The actual picker, edits, form validation, save and reopen were exercised through Chrome. Block/background library integration beyond the primary image block, narrow-screen layout, live impersonated-customer acceptance and actual received mail remain further checks.

### Existing-sequence compatibility follow-up — in progress

The additional real-mail compatibility journey found a genuine legacy funnel regression: its caller supplies the original routing arguments, but the later debug backend made an extra argument mandatory. The task catches the resulting TypeError, leaving the queue row pending. This was confirmed in the live task log and reproduced in isolated tests. The compatibility correction makes the newer debug map optional; native and existing provider selection are preserved. Eight new tests exercise the original call contract, actual legacy dispatch with the real route selector and audience encoder, suppression, completed-row non-resubmission, and transport-failure retry eligibility. With the original signature restored in an isolated process, six tests fail; with the correction, all eight pass. Deployment and real received-message acceptance of this follow-up remain pending.

Read-only live checks rendered all 67 existing funnel/automation emails. Chrome checked all 51 Beacon funnel emails and all seven Beacon automation emails against independent subject fingerprints, plus the published 21-node workflow and saved entry/re-entry/exit settings. All 76 original sequence/email configuration digests remained unchanged. Fifteen unique referenced canonical image files passed local-file and public HTTPS checks. An unpublished welcome draft was preserved and excluded from the live delivery copy. Three selected published nurture messages, one published welcome message, and all seven Scorecard emails have isolated owned copies; original audiences and schedules were not edited. Actual progression is not yet claimed.

The owned automation customer initially had automation disabled, and the private fixture used a noncanonical tag. Its original flag is recorded for restoration, and only the owned test copy now uses the canonical tag. Publication correctly refused one-minute waits; the copy uses the supported five-minute minimum. These harness corrections are separate from the confirmed routing defect.

### Legacy correction deployed and exact-binary checks

The routing correction is now live in de30417e. Its final clean local backend run passed **2,832 tests with 34 guarded skips**. The separate exact baked-image run passed **2,568 with six skipped**, with all API imports and source digests checked against the image. The frontend remains the previously tested **622 passing tests in 40 suites**; no frontend code changed in this routing release. The hardened worker rehearsal also passed.

An actual received welcome footer was opened through Chrome. GET showed confirmation without withdrawing consent. Clicking Unsubscribe changed only the intended Monty test contact and immediately exited its active automation wait, clearing its wake time. Repeated body confirmation and signed one-click POST were idempotent. The remaining no-later-message check runs through normal timer ticks.

A separate SMTP TLS candidate passed **115 native tests/subtests**, **11 host-renewal safety tests**, and the exact AMD64 binary passed **657 isolated SMTP deliveries** (640 bulk plus 17 transactional), restart, retained suppression and real EDCOM/PostgreSQL reconciliation. No deliveries were lost or duplicated. Its actual listener passed TLS 1.2/1.3, renewal without restarting, invalid replacement rejection/recovery and foreign-hostname rejection. Those tests had no public egress; they do not establish live deployment.

Current original-content finding: the first saved Scorecard email says “clicking here” but has no saved destination link on that call to action. The received copy matches the original, which contains only its unsubscribe link. No destination has been invented and no original content changed.

Two Growpoint email views also passed against independent subject fingerprints. Six historical message records have no customer owner row; they were rendered read-only but cannot be assigned a legitimate impersonated customer journey without an ownership decision. Automatic approval review rejected a broader unnamed-customer content query; subsequent checks stayed within named and owned accounts. This is a coverage limit, not a passed journey.

### Managed reporting destination order

The current record is valid, but EDCOM is the third reporting destination. A [manual precaution is prepared](dmarc-beacon-handover-follow-up-2026-11-08.md) to put it first while preserving all existing destinations and policy. Receiver limits are a possible factor, not an established explanation for the pending genuine report. No DNS change was made.

### Personalised tracking-link regression — isolated follow-up

The actual tracking handler changed phil+tag@example.test to phil tag@example.test when inserting a personalised destination query value. A separate actual AMD64 SMTP send demonstrated that the preceding generated tracking URL also changed reserved values before the click reached that handler. Both failing baselines are retained privately.

The correction URL-encodes generated tracking parameters and destination query values while retaining ordinary HTML escaping, field defaults and existing non-query link substitution. The complete native suite passed 124 test/subtest events with no failed tests; the package without tests is reported separately. Exact rebuilt-binary, load, recovery and live activation checks remain open. The prior TLS-only candidate remains staged and has not replaced the live sender.

Coverage clarification: the two previously identified Growpoint funnels are inactive (one has no active flag and one is explicitly false). Their email views and read-only rendering passed. They were not activated or sent as part of this compatibility test. The six unassigned historical messages remain separate ownership-limited records.
