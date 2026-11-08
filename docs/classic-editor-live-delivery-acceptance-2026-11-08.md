# Classic editor and live delivery acceptance — 8 November 2026

## Current checkpoint

Candidate `d3fe503823c370e450d1eef100f4a3fad20c29da` passed code, browser and hardened-runtime gates, and its encrypted pre-update checkpoint was independently restored. Activation then refused the new migration because the release configuration omitted its explicit allowance. The guard ran before any schema change or container replacement. The unchanged original release `664193bf` was deliberately recovered after checking container identities/policies, configuration digests, absence of both new tables and migration row, the reserved worker pair and public HTTPS. No database restore or delivery replay was performed. Production acceptance remains pending a corrected release.

## Implemented

- A customer-owned image library is the default image insertion dialog in the classic editor. Customers can search, filter by category/tag, rename, tag, archive and restore images, or upload a new image.
- Duplicate bytes reuse the existing physical image. Archived images remain available to previously sent emails. No bulk deletion or merging of visually similar signature files is performed.
- Existing locally hosted images are indexed in bounded batches from that customer's saved email documents into **Legacy images**. The importer does not expose another customer's files or enumerate the shared image bucket.
- The toolbar remains visible while the body of a long email scrolls.
- Read-only review also loads correctly when its page supplies no personalization fields.
- Prepared 2048-bit DKIM keys have DNS/drift/ownership guards for coordinated activation. Activation and received-message verification remain pending at this checkpoint.

## Executed automated checks

- Full local backend: **2,835 passed, 23 guarded skips**.
- Final full frontend: **613 passed in 39 suites**.
- Final focused image-library/editor security tests after the browser-discovered correction: **27 passed**.
- Exact baked backend image: **2,560 passed, 6 skipped**; all imported API modules were independently asserted to come from the baked `/api` image, with source digests checked. This is a separate environment from the local run; counts are not combined.
- Hardened worker-policy rehearsal passed against the candidate image and actual production restrictions. Isolated services used disposable data and could not send externally.

## Actual Chrome journeys completed before deployment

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

## Outlook

The owner authorized only profile and mailbox-read access. A private Graph probe independently rechecked the exact intended account, Inbox and Junk access, token refresh, and an empty unique-nonce search without changing messages. No sending or mailbox-write OAuth scope was granted. Received test mail and authentication remain pending.

## Remaining acceptance gates

1. Finish verified pre-update recovery and activate the guarded release.
2. Repeat live admin and impersonated-customer image-library journeys.
3. Activate the published DKIM keys with a fresh exact DNS check and unchanged-source guard; verify native persisted settings.
4. Send small controlled messages to the owned IMAP/Outlook accounts, inspect actual received MIME and signed links, and reconcile delivery/suppression history. Restore any temporarily changed test-only route/consent state.
5. Capture and independently restore the accepted current state, then reclaim only obsolete unmounted installation/build data to restore at least 150 GiB free.
6. Genuine managed DMARC arrival still gates Beacon's handover. Its original two-hour IMAP connection remains enabled. Spamhaus is deferred; provider enrolments, long-term Inbox-placement evidence and coordinated incoming SMTP TLS configuration remain separate open items.

## Deployment preflight correction

The standalone deployment tool now reads the applied migration inventory in a read-only transaction during staging and compares it with the candidate's known/approved migrations, before any maintenance stop. The original in-migration guard remains in place. Three new cases cover missing approval, explicitly approved pending work and unknown approvals; the focused deployment suite passed 68 tests. The failed activation journal and deliberate recovery evidence are retained.

The complete private deployment/recovery-tool suite passed **291 tests** after this correction. The tested guard is installed in the live operator toolkit; only `add_image_library` is explicitly approved for the next build. Previous tools/configuration are preserved.

## Structured classic builder acceptance checkpoint

The structured block builder is a separate editor from Summernote. Its image blocks, block backgrounds and email background now share the same customer image library through the established same-origin session client. Its selected Draft.js text toolbar is sticky; generated email markup excludes it.

The final frontend run after this integration passed **622 tests in 40 suites**; the focused editor/library set passed **51 tests**. The production build succeeded. In actual Chrome, an ordinary fixture customer opened a saved classic draft, selected its existing signature block, opened the library, reused the expected owned signature and saved per-email alternative text. A real keyboard text selection enabled formatting; after scrolling to paragraphs 30–64, the toolbar stayed visible and Bold affected the exact originally selected fifth paragraph. Separate paragraphs were inserted after the third and fiftieth originals.

Independent database readback retained all 64 originals, exactly two added nonempty blocks, the original image URL, actual 240 × 60 dimensions and saved alternative text. A real no-edit reopen/save left the persisted parts/body styling/HTML byte-identical (SHA-256 `101a7872a304fe968943651440941b954b71bec06b5fe17c099f93ffde9a7d82`). The normal form caught a missing synthetic sender address, switched to its details tab and saved after correction. The structured library opened/closed without an application console exception; Chrome extension messaging notices are separately identified.

Native drag automation could not insert blocks in the blank disposable canvas. The saved image/text blocks were therefore seeded directly in that isolated fixture before the editing journey; drag-to-create is not claimed as verified. The actual picker, edits, form validation, save and reopen were exercised through Chrome. Block/background library integration beyond the primary image block, narrow-screen layout, live impersonated-customer acceptance and actual received mail remain further checks.

## Existing-sequence compatibility follow-up — in progress

The additional real-mail compatibility journey found a genuine legacy funnel regression: its caller supplies the original routing arguments, but the later debug backend made an extra argument mandatory. The task catches the resulting TypeError, leaving the queue row pending. This was confirmed in the live task log and reproduced in isolated tests. The compatibility correction makes the newer debug map optional; native and existing provider selection are preserved. Eight new tests exercise the original call contract, actual legacy dispatch with the real route selector and audience encoder, suppression, completed-row non-resubmission, and transport-failure retry eligibility. With the original signature restored in an isolated process, six tests fail; with the correction, all eight pass. Deployment and real received-message acceptance of this follow-up remain pending.

Read-only live checks rendered all 67 existing funnel/automation emails. Chrome checked all 51 Beacon funnel emails and all seven Beacon automation emails against independent subject fingerprints, plus the published 21-node workflow and saved entry/re-entry/exit settings. All 76 original sequence/email configuration digests remained unchanged. Fifteen unique referenced canonical image files passed local-file and public HTTPS checks. An unpublished welcome draft was preserved and excluded from the live delivery copy. Three selected published nurture messages, one published welcome message, and all seven Scorecard emails have isolated owned copies; original audiences and schedules were not edited. Actual progression is not yet claimed.

The owned automation customer initially had automation disabled, and the private fixture used a noncanonical tag. Its original flag is recorded for restoration, and only the owned test copy now uses the canonical tag. Publication correctly refused one-minute waits; the copy uses the supported five-minute minimum. These harness corrections are separate from the confirmed routing defect.
