# Automation draft cleanup

Removing or disabling a configured reply path removes its exclusive draft nodes. Nodes still reachable from the normal start or the new active reply destination remain. The same reachability rule removes disconnected nodes on every draft save and publication, including legacy orphan exits and disconnected cycles.

The client applies cleanup before saving and before binding a publication review. The API independently enforces it for older clients and direct requests. Traversal follows actual ordered fall-through, condition branches, traffic splits and Go to targets, stopping at Exit and Unsubscribe. Duplicate node IDs still fail validation. Pending move instructions for removed nodes are discarded.

Saving does not rewrite the published workflow or move live contacts. Publication impact uses the cleaned candidate; occupied removed steps retain existing review/resolution safeguards. Successful publication persists the same cleaned draft and published node set atomically. There is no startup migration or bulk rewrite of existing customer automations.

## Verification before release

- Docker: 37 automation frontend suites, 656 tests passed.
- Docker: 328 execution, cleanup, cross-removal and consent-exit tests passed. Focused publication-impact, migration, cross-enrolment and reply checks also exercised connected reply fixtures. Their reply roots are now configured in the same save as their nodes, matching the new save contract.
- Chrome: an owned local unpublished fixture initially contained a valid reply path plus an orphan Exit. Save removed the orphan while retaining the reply path. Disabling reply handling and saving removed its two exclusive nodes. Hard refresh showed only the two normal-path nodes, Save disabled and no additional path. Independent SQL confirmed stop_on_reply=false, reply_node_id=null, published_revision=0 and zero enrolments. Account automation processing remained disabled.
- The earlier table/layout release 8a18356964f100cbef69ac5d72f1180d4ac2ee08 completed all gates, including 98 frontend suites / 986 tests and 20 extra baked backend tests. Production contact headers displayed Added and both direction controls. User edits to engage/excite reply settings during that release are intentional and must be preserved.

## Deployment requirements

This changes data written by future user saves/publications. Use the normal release path with an encrypted pCloud backup and independent restore verification. Require exact candidate build/runtime checks, pre/post public asset verification and live Chrome acceptance. Preserve customer settings and do not publish or process real customer journeys as an acceptance side effect.

The final Chrome pass also deleted the configured reply node directly through its trash control. Its exclusive tail disappeared, save persisted only the normal two nodes, reply_node_id became null, stop_on_reply remained true (Stop immediately), and the fixture remained unpublished with zero enrolments. The deletion dialog now explains reply-path cleanup and removal of disconnected steps; its 73 focused UI tests passed.

An early backup attempt for intermediate candidate f9ea622 was refused by the build's worker lock before capture. Its failed receipt is retained. The final candidate must start a fresh normal backup after build completion; no lock checks are bypassed.
