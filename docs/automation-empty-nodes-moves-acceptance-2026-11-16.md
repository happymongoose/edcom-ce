# Empty automation nodes and grouped moves — 16 November 2026

Owner authorised implementation/deployment and explicitly requested no pre-update backup. The affected real automation must not be published or edited by acceptance checks.

## Behaviour

- Skip contact-move decisions for nodes without unfinished enrolments. Recompute occupancy under the existing publication lock. Terminal historical enrolments do not block publishing; execution claims and invalid workflow references still do.
- Suppress empty pending-removal cards, connectors, summaries and review-move links in graph/list views. Unknown counts remain visible, not assumed zero.
- Offer “This node only” or “This node and all nodes below it”, with an exact list before confirmation. Group traversal follows executable paths, includes branches/endings, preserves stable IDs, protects externally shared continuations and terminates loops. Reject destinations inside the group. Preserve original-path endings and explicit shared connections; moved endings still end their paths, so any continuation beyond them remains visible as an unconnected path.
- Record a draft-only review-if-occupied marker for empty moved nodes. A new arrival before publication requires explicit contact review rather than silently inheriting a default action. Occupied group members each receive a bounded publication decision. Reviewing a move decision does not move the node again.

## Verification checkpoint

- Focused isolated backend publication/execution: 291 checks passed, including empty stale decisions with historical exited enrolments, concurrent new arrivals, paused contacts, publication locks and execution claims. The initial old monitor test image lacked defusedxml; rerun used the existing complete security-test image against the same isolated schema and current source.
- First frontend gate: 107 checks passed. Updated the old empty-draft expectation to omit the zero-contact ending; retained occupied/unavailable-count assertions. A later regression adds occupied-decision review and suppression of empty review links.
- Actual Chrome, owned disabled zero-enrolment fixture: single-node move saved/reloaded and independently read back; downstream group preview enumerates both branches and endings. Saved group canvas inspected with the original ending, nested branches, preserved branch endings and explicit unconnected destination continuation. No real customer mutation or message send.
- Full exact-candidate server gates, final Chrome checks, public assets and live read-only publish-impact acceptance pending at candidate creation.

No migration is introduced. Application rollback retains database and queue state; older code cannot interpret the new draft-only marker, so workflow editing/publication should use the updated runtime. No automatic customer publication is performed.


## Completed local Chrome and refinement checks

Final focused frontend gate: **110 passed across three suites**. Grouped moves now choose scope before validating the path: actual Chrome caught that a preliminary single-node move could reject a valid moved loop. Its regression verifies the dialog remains available and the loop target is preserved. Occupied move decisions can be reviewed without moving again, including a newly occupied ending; empty review links remain absent.

Actual Chrome saved/reloaded the single move, then previewed and saved a seven-node group containing a nested branch, both child waits and both endings. Independent database readback confirmed stable IDs, preserved branch targets and the exact new order. Deleted an empty published ending and used Review and publish on this owned zero-enrolment fixture: revision advanced to two with no contact-migration blocker. The fixture account remained automatically disabled. A second actual group move contained a wait/Go to cycle: Chrome rendered one bounded reference rather than expanding endlessly, and the saved draft reloaded normally. Console had zero messages; a hard-refresh network check had zero failures among 23 requests after filtering successful 200/304/101 responses. The group dialog was visually checked at iPhone SE 375 x 667; selector, preview, help and both actions were readable/reachable. Device emulation was then disabled.

The first server production build correctly rejected an unused import; it was removed, retaining the failed-build evidence. Later build-only candidates were superseded before activation as the browser refinements were added. Only the final exact candidate will be activated. No customer automation was edited or published during this work.


## Final deployed acceptance — 16 November 2026, 12:25 UTC

- Live commit **6f8f0b261fb9e5c1f3945920f22263114bc0143f**, version **1.20261116.121608.cff651e0d08b**. Activated at 12:23:17 UTC; durable release complete at 12:24:09 UTC. The prior 063cfd1 application is retained as fallback. The superseded build-only candidates were not activated.
- Owner's explicit no-backup instruction was honoured. The official release receipt records `explicit_backup_skip` and `backup_created: false`. No migration, database replacement or queue purge occurred. Existing recovery evidence was preserved; no automatic data restore is allowed.
- Exact final server gates passed: **796 main backend tests**, the additional isolated runtime/private-tool checks, and **915 frontend tests across 85 suites**. Relevant local gates were **291 isolated publication/execution checks** and **110 focused frontend tests**. Counts overlap; do not add them. vexp is still indexed to Beacon and reports no impacted EDCOM tests; actual source/Docker evidence was used.
- Before activation, exact immutable assets were staged without overwriting older hashed content. After activation, exact public HTML/manifest and **25 runtime assets** passed status/MIME/digest checks; **23 previous runtime assets** retained their digests and all **seven** missing-asset probes returned 404.
- Actual production read-only assessment of **Follow-up: Scorecard (MAT leader)** returned **zero blockers**, zero contact-move decisions and zero removed-node contact cohorts. Its six historical enrolments are all exited. Database readback confirmed the automation draft was unchanged. No customer publication was performed. This directly verifies removal of the owner's reported blocker without modifying their saved workflow.
- Real Chrome acceptance is detailed above: single/group moves, nested branches/endings, a saved bounded loop, empty deletion/publication, independent save/readback and phone-width dialog controls. The final production browser navigation reached the customer email editor; no live move or Publish click was exercised on customer data. The target publish assessment was independently checked through the installed production code with read-only database settings. The original customer automation tab was not refreshed or edited by acceptance; its existing page needs a user refresh to load the new editor.
- Only the owned local fixture automation was archived. It has zero enrolments, automatic processing remains disabled, and its saved loop target was independently checked. The original fixture account and unrelated automations remain. No real email was sent for these UI checks.
- All expected release roles, the init-backed scheduler and next-topology inventory passed final health checks. Four transient Python children seen immediately after handover were absent on recheck; the previously known managed-receiver postsuper zombie remains. Guarded cleanup retained active plus one fallback installation and protected recovery assets; **125.6 GB free**, below the preferred 150 GB. No backup-cache pairs were retired.
- Availability evidence: server-side public HTTPS monitor had **62 samples / zero failures** during the final release. Independent workstation monitoring spanned build, activation and postactivation: **317 probes**, including **13 HTTP-000 / curl-28 timeouts**, each followed by a successful response within **4.3 seconds**. Cause was not established; this is not a claim of uninterrupted workstation connectivity. Separate actual Chrome hard-refresh acceptance reported no failed application requests.

Evidence locations: server routine-runs/6f8f0b261fb9e5c1f3945920f22263114bc0143f, diagnostics/frontend-6f8f0b261fb9e5c1f3945920f22263114bc0143f, and the copied sanitized read-only assessment. Workstation gate/probe logs remain under /private/tmp/edcom-updates-*; no credentials or raw messages were included.
