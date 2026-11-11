# Shared editor toolbar padding: release acceptance

Deployed application: f4b718c5a5ca52c6e87af14d38e76af0063fdd1c.
Version: 1.20261111.084117.e5a665e48164. Routine release and worker handover
completed at 08:49:05 UTC on 11 November 2026.

The prior control-gap audit missed the shared header's outer insets. The fix adds
16px vertical and 20px horizontal padding, aligns the title and back control,
uses a 20px arrow within the existing 40px click target, and retains wrapping of
the title/actions. The new ed-save-toolbar hook scopes the layout. Legacy
interface presentation and every action handler remain unchanged.

## Executed verification

- Local Docker: four focused frontend suites, 58 tests passed; vexp reported no
  parse/import errors and its two impacted suites were included. Diff check clean.
- Docker Chromium: the exact long automation title and Publish/Pause/Save controls
  at 1440, 1240, 1024, 768 and 390 pixels. All five header-inset, icon/target,
  overlap and document-overflow checks passed. Narrow actions wrap beneath the
  title. Published appearance was intercepted in a local GET response only;
  there were zero writes and zero script errors. Screenshots reviewed.
- Connected Chrome before activation: administrator Customer Settings shared
  header rendering and Save menu opening/dismissal checked on the owned local
  fixture, without saving. The initial local Back action was interrupted and is
  not claimed; the same control was subsequently accepted in the live journey.
- Server exact-image backend/deployment tests and production-runtime rehearsal
  passed. All 69 frontend suites / 757 tests passed on the frozen candidate.
- Source compatibility review confirmed application changes are restricted to
  SaveNavbar.js (CSS class only) and WorkspaceShell.css. API/schema, scripts,
  services, configuration and unversioned public assets are unchanged.
- Independent candidate extraction: zero retained static filename/content
  collisions. Normal pre-switch asset staging and pre/post-switch verification
  gates passed. An additional public HTTPS check verified exact HTML/manifest,
  25 runtime assets, MIME and content digests, including index.css/editor assets.
  Missing static files returned 404. Previous hashed assets/fallback retained.
- Connected Chrome after activation: direct navigation and hard refresh of
  Nurture: SEMH Scorecard (excite, deputies and heads), normal rendered title and
  Publish/Pause/Save controls, balanced arrow/padding, Save dropdown open/dismiss,
  Back to automation list and browser history return. No save, publish, pause,
  content edit or consent action was submitted. Developer tools and only the
  temporary review tab were closed; original user tabs remain intact.
- Console inspection showed zero messages at the inspected point. Settled live
  reload network filter excluding successful 200/304 responses: 0 / 20 requests.
  The extension tab API failed, so native Chrome provided actual UI acceptance.

## Operational boundaries and receipts

The user explicitly requested no backup and no sleep. The supported routine
--release-no-backup path recorded explicit_backup_skip / backup_created=false.
No migration, database replacement, queue purge or live acceptance email send
occurred. The Mac was left awake.

Server-public availability: 58 samples, zero failures. The independent workstation
probe had 42 samples and four intermittent two-second timeouts. These remain
separate vantage points; this is not a universal zero-downtime claim. Public
asset verification and live Chrome navigation/reloads passed after activation.

Private evidence: /root/edcom-git/diagnostics/toolbar-f4b718c and
/root/edcom-git/routine-runs/f4b718c5a5ca52c6e87af14d38e76af0063fdd1c.
Local geometry report/screenshots: /private/tmp/edcom-toolbar-check.
