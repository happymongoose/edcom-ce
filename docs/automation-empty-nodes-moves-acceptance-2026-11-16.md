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
