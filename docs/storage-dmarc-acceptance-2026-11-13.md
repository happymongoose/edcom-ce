# Storage retention and English DMARC findings — 13 November 2026

Current status: this scope is deployed and accepted on live candidate `a5b14513d4183d179a40e4574720f68469980121`. About 138.8 GB is free, below the desired 150 GB. One harmless historical receiver zombie remains. Raw DMARC IMAP deletion has not been enabled.

## Implemented and locally verified

Recorded the owner's desired 150,000,000,000-byte free-space target and active-plus-one-previous installation policy in `server-storage-and-dmarc-operations.md`. Private release tooling now inventories and locks deployments, builds and backup work, protects runtime/recovery references and private/dirty checkouts, archives diagnostics, and retires only reproducible obsolete releases and owned stopped containers/images/cache pairs. The installed update client invokes opted-in maintenance before release upload and after completion. No volumes, live data or actual backup payloads are pruned.

Two reviewed production cleanup plans completed. Receipts: `retention-receipts/1794600206019509362.json` and `1794600722586253395.json`. Forty obsolete checkouts, 225 known stopped containers and unreferenced associated images/cache pairs were retired. Two checkouts remained. Available space rose from roughly 21 GB to 134,529,519,616 bytes (46% used). The desired 150 GB was not reached; recovery payloads and required original runtime installations were preserved.

Three zombies were found, not one: two adopted Python children under the cron container's PID 1 and one Postfix helper under the managed receiver's Python PID 1. Zombies do not explain disk consumption. New cron containers use Docker init; safe drain handles both legacy PID-1 cron and init-backed cron, freezing the actual daemon and checking all remaining live descendants before termination. A real isolated scheduled-job rehearsal under production capabilities/read-only/group settings preserved active jobs across legacy, first-init and next-init generations. Both init generations reaped adopted orphan children, and the actual scheduler topology preflight accepted all three generations. The receiver is not restarted just to clear its harmless historical zombie.

DMARC now presents an account-scoped English summary of periods ending within 14 days, including full dataset totals, failure-prioritised source cards, receiver-reported rejection/quarantine and recognition of account-assigned published EDCOM servers. Either aligned SPF or DKIM suffices. Overlapping receiver claims are not represented as unique deliveries or Inbox placement. Source display is bounded to 100; aggregate totals are not truncated. No DNS/consent/sending settings change.

Raw DMARC IMAP remains read-only. Proposed retention is 30 days for successfully imported raw emails, retaining parsed reports and processing receipts and preserving failed/unprocessed mail. This recommendation is not enabled deletion. Dedicated reply-mailbox deletion is a separate policy.

## Executed checks

- Backend: 66 passing tests across insights, reporting, managed reception and mailbox processing, using isolated disposable PostgreSQL/cache containers.
- Frontend: 83 suites, 890 tests passed, including English summary, escaping, bounded source display and stale collector warning.
- Private release/retention/install regression suites: 81 passed.
- Native Chrome: local owned fixture showed 8 of 10 reports passing, 2 failures first, and excluded a 16-day-old 100-failure report from summary totals. Desktop and iPhone SE (375 × 667) layout checked; network view showed no failed requests. Development console retained SockJS unload-policy/development-restart messages, requiring refreshed production console acceptance.
- Real cron rehearsal receipt: `/private/tmp/edcom-cron-init-rehearsal.json`; helper digest `2a0dc58ec13e4613d89eb7c7324b26efad3438b4425247184fd8b93d4ef342c7`.
- `git diff --check` passed. vexp was indexed to a different checkout and returned no changed files; actual EDCOM tests are authoritative.

## Deployment gates

Pending at candidate creation: fresh encrypted backup and independent isolated restore after cache cleanup; exact public static assets before/after activation; real live Chrome and independent counts; init-backed production cron health; automatic post-release retention and final free-space readback. Append actual evidence after completion.

## First live activation completed

Candidate `44bd504fcaabf5b9f81f5a46f6e35cab7980f560` completed, retaining `021a619eec030d7b8e4008e2be0c030c30526459` as fallback. Exact public checks passed for 25 candidate runtime assets, 23 retained previous runtime assets and seven missing-file 404 probes. Server public monitoring recorded 48 samples with zero failures. The real live Chrome summary matched independently aggregated 180 reports / 30,037 claims / 29,730 aligned / 307 failures; failure sources and the 90-more disclosure were exercised. Hard refresh had zero failed requests among 24, and the live console had no messages.

Fresh encrypted pCloud snapshot `95a413acbc54d79c6c1dca2d065ad5beb5a5a877b5784cfa1f1bc8d7ec772c6b` was verified at 20:39:22 UTC. Independent encrypted database readback and network-isolated restore passed at 20:41:52 UTC, matching all **230** restored table counts. No live restore or queue replay occurred. The earlier build-lock backup refusal for unused candidate `368748a` remains recorded; it did not modify live services.

Final private safeguards passed 83 tests, including pending image/manifest protection and archived-receipt ownership of build-only images. Future server checks now execute the new tests through their direct unittest entrypoints. Obsolete build-only images require a retained clean-source release receipt; unrelated tags remain protected. Pre-release cleanup receipt `1794602391074277306.json` retired one unused candidate and 78 obsolete images. A separate locked cleanup of unused cache in the dedicated `edcom-git-build` docker-container builder reduced it to a maximum 4 GB with 2 GB reserved, recovering 5.7 GB; receipt `diagnostics/owned-build-cache-1794602433015594778/receipt.json`. It did not prune runnable images or volumes.

Automatic post-completion cleanup ran successfully: receipt `1794602595436783893.json`, one old checkout, seven stopped containers and four obsolete images retired. Exactly active plus one fallback checkout remained, with **139.7 GB available**, below the desired 150 GB. Actual backup payloads, failed-attempt evidence and required original runtime installations remain protected.

Production cron has Docker init and daemon PID 7. Full next-topology inventory passed; every expected role was running. Only the managed receiver's old `postsuper` zombie remained. Scheduled host-health observations succeeded after cleanup.

### Mobile correction identified after the first release

Browser zoom differed between local/live tabs; reset it to normal before assessing layout. At normal 375 × 667, the production long `mailto:` reporting alias still visibly overflowed its card. The local owned fixture with a realistic long alias verified that scoped wrapping on `.deliverability-page` and its `code` elements keeps it inside the card. This CSS-only follow-up changes no backend, migrations, runtime data or sending behaviour; use the supported no-backup release path while retaining compatibility, exact-asset and real-browser gates. The encrypted recovery evidence above remains intact. Final mobile/live acceptance is recorded below.

### Follow-up release gates and build correction

The first `7d00bd6` build stopped before frontend tests because the newly added retention test's direct entrypoint lacked its import path. Added the same explicit tool-module path used by the existing private tests, reran it without `PYTHONPATH`, and installed the correction. The supported infrastructure-only build retry then passed all backend checks and 83 frontend suites / 890 tests. Failed-attempt diagnostics remain retained.

Pre-activation staging then correctly rejected an immutable collision: `main.25e07d4b.js.map` had different debug content under the same filename after the CSS-only edit. The old JavaScript itself was unchanged. No existing asset was overwritten and this candidate was not activated. The frontend now records its frozen release version in an invisible `data-edcom-build` attribute; the production build supplies that version as `REACT_APP_EDCOM_BUILD`. This also makes JavaScript/source-map names distinct for later CSS-only releases while preserving debugging files. Frozen-build regression tests verify that changing only CSS produces a distinct injected release version. No backend, schema, consent, email sending or runtime data behaviour changes in this follow-up.


## Final live acceptance

Live commit `a5b14513d4183d179a40e4574720f68469980121`, version `1.20261113.210338.270514fe7102`, completed with `44bd504fcaabf5b9f81f5a46f6e35cab7980f560` retained as its one fallback. This frontend-only follow-up used the supported `--release-no-backup` path: backend/schema/storage/sending behaviour were unchanged, and the fresh encrypted recovery evidence above remains intact. Both real deployments had zero failed public HTTPS samples (48 and 47 respectively).

- Actual isolated CSS-only compilations produced different JavaScript **and** source-map filenames; both contained their expected injected release identifiers. Receipt: `diagnostics/edcom-css-only-build-proof.json`. The old map was never overwritten. The exact final public JavaScript contains the frozen production release version.
- Final candidate server gates passed, including 761 main backend tests and 83 frontend suites / 890 tests, plus runtime/release checks. Focused local DMARC tests: 66 backend and 18 frontend. Final private retention/client/release/install suite: 85 tests; frozen-build/tool suite: 17 tests. Direct entrypoints were also run without `PYTHONPATH`.
- Exact post-activation public checks passed: 25 candidate runtime assets, 23 retained previous runtime assets and seven missing-static-file 404 probes. Public HTML/manifest, MIME types and content digests matched the exact candidate.
- Real Chrome hard refresh: zero failed requests among 25 (successful 101 WebSocket upgrades excluded from the failure filter), zero console messages. Desktop and iPhone SE 375 × 667 inspected at normal page zoom. The actual long reporting alias now wraps inside its card; summary/source cards and spacing remain readable. Both review tabs returned to administrator views; disposable local report and long-address fixtures removed.
- Live summary independently reconciled: 180 reports, 30,037 receiver claims, 29,730 passing either aligned identity check, 307 failures. All displayed source counts/dispositions matched independent aggregation. The summary cap of 100 out of 262 source/domain combinations did not truncate totals. Report collection was current. The normal IMAP check succeeded at 20:45:42 UTC under the new init-backed scheduler, with subsequent managed collector heartbeats observed.
- The second actual deployment safely drained an already init-backed scheduler: daemon PID 7 frozen, idle explicitly acknowledged. Final full topology inventory passed; all expected roles ran. Only the old managed receiver `postsuper` zombie remained. No live SMTP restart was done just to hide that warning.
- Final pre-release retention receipt `1794604217319495638.json` retired two obsolete checkouts, including the failed retry copy, after preserving diagnostics. Post-completion receipt `1794604276348364530.json` retired one old checkout, seven stopped containers and four obsolete images. Exactly current `a5b1451` and fallback `44bd504` remained in `checkouts`. Available space: 138,793,689,088 bytes, about **138.8 GB**; the 150 GB preference remains unmet. Required original runtime mounts, production data, actual backup payloads and failed-attempt evidence were preserved.
- All retention runs after the encrypted readback/restore retired **zero** backup-image cache pairs, so that recovery verification remains current after the cache work. Scheduled host observations succeeded after cleanup. No DMARC raw email was deleted or marked read; the 30-day successfully-imported-mail recommendation remains a proposal, with failed/unprocessed mail retained.

Remaining operational limits are the desired free-space shortfall, the harmless historical receiver zombie (clear during a planned receiver recreation with a reaping init), and raw IMAP retention being read-only. No further application changes are pending for this scope.
