# Velocity email engagement rates

Implemented 23 November 2026. Baseline checkout and completed live release:
`e13729f6a01c5e3d1d59a810f58b61f809ab7c23`.

Transactional template cards, automation email rows, and Velocity send-email nodes
show OR, CTR and CTOR. Rates use confirmed Velocity delivery admissions, with each
message counted once. Clicks imply an open. OR and CTR divide by deliveries;
CTOR divides by opens. Missing denominators display an em dash. Postmark-only
email rows and Postmark nodes omit Velocity metrics. Mixed-provider emails report
only their Velocity messages. Rates cover retained recorded history.

Automation email rows show each current subject variant while a test is collecting
or observing. Once a winner is selected, only its subject and rates appear. These
rates include subsequent Velocity sends assigned to that winner, rather than only
the experiment's frozen decision cohort. Reading results never selects winners,
changes allocation, releases gates or sends mail. Nodes repeat email-wide totals.

Historical transactional logs did not persist template identity. New submissions
retain template ID, send ID and normalized envelope recipient. Older unattributed
sends are excluded, with an explanation above the cards; they are never guessed
from tag or subject. No schema migration or historical backfill is introduced.

## Automated checks

All application checks ran in Docker, using disposable PostgreSQL/Redis fixtures
or the existing frontend image. No production mail or subscription changes.

- Backend impact suites: 822 passed (26 modules covering automation execution,
  subject tests, engagement, cross-account journeys, consent, replies, transactional
  logs and queue reservation).
- Final focused backend: 50 passed, including the real transactional submission
  route's template/envelope identity and rates readback, deduplicated delivery
  receipts/clicks, account isolation, unconfirmed sends, mixed providers, active
  subjects and post-selection winner sends.
- Global domain-throttle regression: 12 passed.
- Frontend automation impact suites: 643 passed across 37 suites.
- Final rate/A-B/template components: 6 passed across 3 suites. The affected
  automation email-list and node-editor suites also passed in the focused run.
- Routine/maintenance deployment and static-asset regressions: 79 passed.
- Production frontend build passed. Repository impact verification reported no
  parse errors or broken imports. `git diff --check` passed.

## Local Chrome acceptance

Actual Chrome, served at loopback port 13002 through nginx as UID/GID 101 with
all capabilities dropped and a read-only root. Backend/database/cache isolated
on an internal Docker network; no workers were started. Synthetic data only.

- Logged in as the disposable customer through the real Login form.
- Direct transactional-template navigation and hard refresh: card read back
  OR 50%, CTR 25%, CTOR 50%, matching four delivered messages, two opens and one
  click. Normal envelope icon and Actions control rendered.
- Direct automation navigation: expanded Automation emails; ordinary email read
  back 50/25/50. Running A/B row showed A=50/25/50 and B=25/0/0. Selected row showed
  only A and its figures. Postmark-only row had no rates.
- Visual workflow: rates rendered directly below the subject. Non-A/B welcome
  node showed the same 50/25/50 totals; A/B nodes showed email-wide aggregates.
- iPhone SE emulation (375px): editor switched to its existing list layout and
  the rates wrapped within the cards. Postmark list node omitted rates.
- Browser back navigation and hard refresh returned to the same template rates.
- Chrome Console showed zero messages during the authenticated automation journey.
  Nginx logs showed successful authenticated API and asset requests. The initial
  unauthenticated direct-route request returned the expected 401; signing in via
  `/login` supplied the valid-session control.

Live activation, public immutable-asset verification, recovery receipts and live
Chrome acceptance are recorded by the deployment tooling and session follow-up.

## CTOR terminology correction

The user clarified the standard abbreviation **CTOR** (click-to-open rate).
All new labels, tooltips, response fields and tests use `CTOR` / `ctor`.
The final focused UI rerun passed 35 tests across five suites; the final backend
engagement rerun passed all four PostgreSQL tests. The initial uploaded candidate
was never activated: only its workstation release follower was stopped while its
server-owned build was allowed to continue. The corrected candidate requires its
own build and activation through the normal release workflow.
