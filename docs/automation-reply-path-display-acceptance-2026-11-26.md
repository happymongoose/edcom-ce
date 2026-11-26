# Reply paths incorrectly shown as unconnected

26 November 2026. Fixed and accepted locally; production deployment pending.

## Diagnosis

The three production Chrome tabs were the Scorecard **excite** journeys for sencos, MAT leaders, and heads/deputies. Read-only database inspection confirmed that all three still have `stop_on_reply=true` and `reply_node_id=replyJourneyFollowup` in both their editable configuration and published snapshots. Their extra steps are the configured follow-up enrolment and reply-path exit, behind an explicit normal-path exit. They are executable reply destinations, not newly generated random nodes.

The graph's `automationWorkflowPreviewFlow` computed reachability only from the normal first node. `Automation` did not supply the reply configuration to the graph. Consequently a valid reply branch was labelled “Unconnected path” with the false explanation that it could not run.

The corresponding **engage** journeys retain the edits made on 25 November, no follow-up reply nodes, and null reply destinations in both draft and published configuration. The inspected user audit records show edits/publications on those engage journeys that day, with none for the three excite journeys. This inspection found no evidence that the deleted engage nodes returned. It does not establish that no unrelated historical resurrection bug could exist.

Production API labels identified commit `f2326487290394a79fcd43818792eb6d2004aa7b`, matching the local baseline. Production was inspected only; no automation, enrolment, consent or email was changed.

## Change

The Build editor now supplies reply configuration to the graph. A valid, enabled reply destination is an additional reachability root, rendered first among additional paths and labelled “Reply path”. Its downstream connections remain those of the saved workflow. The graph explains the reply entry and provides a “Go to reply destination” button. Genuine orphans remain explicitly unconnected. Stop immediately, disabled reply handling and missing destinations do not create reply paths. Rendering does not change saved nodes or execution behaviour.

This change covers the automation Build editor. The separate read-only per-contact Journey API does not currently project reply configuration; extending that projection and view is outside this fix.

## Verification

- Docker frontend regression run: `docker compose exec -T -e CI=true client npm test -- --runInBand --watch=false 'Automation.*test.js|automationStructure.test.js|AutomationsArchive.test.js'`: **37 suites, 651 tests passed**. Includes reply-root classification, genuine orphans, no mutation, null/disabled/missing destinations, immediate updates and saved configuration reload. Existing structural, publishing, deletion, contact-count and journey tests passed. An initial new test used an ineligible follow-up fixture; supplying a published target corrected the fixture without relaxing its assertion.
- Docker isolated backend run: `UI_TEST_MODULES='test_replies' sh dev/run_ui_backend_tests.sh`: **23 tests passed**. Temporary database/cache/API containers were removed by the runner. Log: `/private/tmp/edcom-reply-path-backend-20261126.log`.
- `docker compose exec -T -e CI=true client npm run build`: **compiled successfully**, with the existing bundle-size advisory.
- `vexp.verify_done`: no parse errors or broken imports. Its automation-dependent tests were included in the frontend run. Existing unrelated contact-tag workspace changes were preserved and excluded from this fix's claims.
- `git diff --check`: passed.

## Actual local Chrome acceptance

Used the existing disabled synthetic customer `GxcMhnZSnsxtWgWwhhdH5a`, with log-only routing. Created owned fixtures `Vfw9ZAQiPccyoDUXBzizgM` and paused follow-up control `aShDyHCfD6wJEFGXLwz7Bh`; neither has enrolments. The graph fixture contains a normal wait and exit, a separate follow-up enrolment and reply exit using the production reply-node identifiers, plus a genuine orphan control. It reproduces the saved graph topology without copying customer email content or contacts.

As an administrator impersonating that local customer:

1. Opened the fixture from Overview and verified normal rendering, the “Reply path” heading, the eligible paused follow-up label and the separate genuine orphan.
2. Clicked “Go to reply destination”; Chrome scrolled and focused the correct follow-up card.
3. Selected Stop immediately in Settings, saved and chose Stay in draft. A hard refresh and independent SQL readback confirmed a null destination with exactly the same saved node IDs and zero enrolments. Existing steps are retained when a setting changes; no new step is generated.
4. Deleted the owned follow-up node and its exit using the actual confirmation dialogs, then published this local zero-enrolment fixture. Reloaded it and independently checked draft and published arrays: both contain only `normal`, `replyJourneyNormalExit`, and `orphan`. Both reply destinations are null; published revision is one; enrolments remain zero. The deleted nodes did not reappear.

The final Chrome DevTools hard-refresh capture showed no requests outside successful 200/304/101 responses (0 of 22 matched the failure filter). Console inspection showed the existing webpack unload permissions-policy violation, with no application exception. Closing DevTools and returning to administration verified exit from impersonation. Both owned local fixture records were then archived and paused, retaining their snapshots and zero-enrolment evidence.

The synthetic customer's processing remains disabled throughout. No real messages or customer subscription changes were involved. Production browser acceptance of the changed candidate and production asset checks remain pending deployment.
