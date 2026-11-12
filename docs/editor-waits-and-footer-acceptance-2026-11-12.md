# Editor, scheduling and HTML footer acceptance — 12 November 2026

## Changes

The previously deployed editor quality-of-life fixes are retained: selecting another email in a node and clicking Edit saves the selection before navigation; classic-editor links can be edited from a caret or a selection wholly inside one link; mixed linked/unlinked selections are ignored; dragging a text selection outside its block retains editing state.

Opening an email from the renamed **Automation emails** section now awaits the automation save. Failed saves retain the edits and do not navigate. A pending-open guard prevents competing opens.

Calendar waits now offer **Exactly**, **After** and **Between**. Exactly retains existing next-matching-time behavior. After allows immediate continuation on a permitted date/day at or after the chosen time. Between uses a same-day window, including its start and excluding its end. A delayed worker outside that window reschedules to the next permitted window. Reversed, empty and overnight windows are rejected.

Duration waits offer **Must be**: any day, weekday, weekend or an individual named day. The entire duration elapses first. A forbidden finish day moves to the next allowed day at the same local finish time in the selected timezone. For example, a Saturday 2pm finish restricted to weekdays becomes Monday 2pm, including across daylight-saving changes. Pausing freezes the remaining duration; resuming reapplies the day rule. Weekdays exclude Saturdays/Sundays; public holidays are not separately excluded.

Existing definitions and already waiting contacts retain their old scheduling behavior. The new rules are opt-in; changing a rule on an occupied wait retains publication safety checks. No schema migration or automatic conversion was introduced.

## Footer diagnosis and received-mail checks

The classic HTML block exported authenticated editor-preview image URLs into its compiled email HTML. A recipient could not retrieve those session-bound images. Interactive previews still use the authenticated proxy; saved exports retain original public image sources. The shared backend sanitizer also recovers valid original public sources from legacy compiled preview URLs without changing the stored authored HTML. Unsafe, duplicate, malformed, nested or credential-bearing targets fail closed. Sanitization and sandboxed preview protections remain enabled.

One pair of verification messages was delivered to an eligible owned burner through the actual Velocity and Postmark transports. Independent MIME parsing verified the intended subject, recipient and sender. Both received bodies contained nine public footer PNGs and no editor-session URLs. All nine sources returned HTTP 200 with valid decoded PNG dimensions. Velocity's sender-domain DKIM verified; Postmark's sender-domain and provider-domain DKIM verified. IMAP reads preserved message flags. Both received-body sandbox previews were visually inspected in connected Chrome: portrait, contact icons, logo, social icons and call-to-action rendered.

Postmark initially received a temporary 451 from the receiving mailbox server and delivered through its normal retry. No resend or queue replay was used. An earlier first-choice burner was already suppressed: its suppression remained intact, and verification moved to an eligible burner. Raw messages, credentials and signed links remain private and outside Git and screenshots.

The customer's authored footer was saved through the actual HTML modal/page-save path. Independent readback confirmed unchanged authored HTML and public image sources in the compiled draft; the underlying published email was preserved at that acceptance point.

## Automated evidence

- Local Docker: **785 frontend tests in 71 suites passed**.
- Local Docker, internal network with disposable PostgreSQL/Redis and real schema/setup: **731 impacted backend tests passed**.
- Backend coverage includes actual execution, all ten duration day choices, automatic processing, calendar boundaries, earliest dates, five-zone named-day matrix, DST gaps/repeated times, delayed workers, pause/resume, invalid publication, occupied-wait publication review, exit/consent, cross-automation actions, provider paths, subject tests, triggers and footer rendering.
- React coverage includes modal buffering/cancel, validation, mode transitions, list editing, summaries and the actual page-save payload/reload path, plus save-before-email deferred success/failure.
- Server candidate: all 785 frontend tests passed again; backend, transactional, deployment, routine/maintenance release and runtime checks passed.
- Initial custom test harnesses lacked the public editor manifest and release callback source mount. Both were corrected and the final suites rerun successfully. Assertions were not weakened.
- `git diff --check` passed. Dependency verification found no parse or import errors; identified impacted tests were executed.

## Connected Chrome evidence

Local customer impersonation: saved a duration weekday rule using the actual API; opening a listed email saved the pending rule before navigation. Independent database readback confirmed the policy. After 09:00 weekdays saved, survived hard refresh and reopened correctly. Between 09:00–17:00 saved and survived hard refresh; end 08:00 disabled Save with the expected validation error. Readback confirmed the full calendar policy and unpublished state. Console contained zero messages. Hard-refresh Network inspection showed only the development websocket 101 outside HTTP 200/304, with no failed requests.

Production baseline 104b9ed: created a fresh named unpublished fixture through the customer UI. Changed a duration from 3 to 4 days without page Save; Automation emails → Actions → Edit displayed Automation saved and opened the correct fixture email. Independent database readback confirmed 4 days, draft status and zero enrolments. Existing working automations were not edited.

## Deployment checkpoint

Footer and email-list fixes: live source104b9ed10498a0102c16410bf453ffa842a43052, release1.20261112.142546.ea10b3434157.

New wait rules: candidate d2ff3f128fad06390dd8a1d200ed6be8b29145a1, release1.20261112.145954.22c512c15804. Activated at 15:07:37 UTC and completed at 15:08:06 UTC on 12 November 2026. Guarded staging/public checks verified the exact candidate HTML, manifest, index/editor assets and immutable static assets before and after activation, preserving prior hashes. An additional independent public HTTPS check verified 25 runtime assets by status, MIME and content digest; missing static assets returned 404. Server availability: 41 samples, zero failures. Independent workstation availability: 35 samples, zero failures. No migration ran.

Connected production Chrome after hard refresh: selected and saved the duration weekday rule and calendar After 09:00 weekdays. Both survived hard refresh/reopen and independent DB readback. Switched to Between 09:00–17:00; invalid end 08:00 disabled Save and showed the expected message. Restored 17:00, confirmed normal rendering and scroll access to the modal footer, then opened the fixture email from Automation emails without page Save. Automation saved before navigation. Independent readback confirmed the full Between policy, retained duration weekday rule, draft/unpublished state and zero enrolments. Return navigation and hard refresh retained the summaries. Final console inspection showed zero messages; a cleared Network log followed by hard refresh showed 0 of 21 requests outside HTTP 200/304. No browser acceptance gate remains open for these affected journeys.

The post-handover inventory, taken before adopting new fields even in this draft fixture, still showed zero automations containing new scheduling keys. Thus no automation using a new rule ran on an older worker during this activation. Actual calendar execution/time-travel tests were isolated Docker tests; no live contacts were enrolled or moved to simulate elapsed time. The original working tab and open wait dialog were restored unchanged; the separate acceptance tab/fixture remains available for review.

No backup, database replacement, queue purge, production enrolment, consent change or customer publication is part of this release. Existing hashed assets and recovery/fallback assets are preserved. Newly published scheduling rules require feature-capable workers; an operational rollback after adoption must pause those opted-in automations or roll forward.
