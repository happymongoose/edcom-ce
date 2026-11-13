# Storage retention and English DMARC findings — 13 November 2026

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
