# Automation editor polish and local container cleanup

Status: deployed and live browser acceptance completed. Application commit
f12ff5e69fdffd1dc98e1cd150af60a99f3db113; version
1.20261111.174929.2e9c86605ba9. Worker handover completed 17:57:06 UTC on
11 November 2026. No production email/content, workflow publication, enrolment,
message-send or contact-consent operation was submitted for acceptance.

## Delivered behaviour

- Removed the visual insertion control beneath Go to cards. The existing target
  selector, destination navigation and saved routing semantics remain available.
- Go to has a pale violet treatment and unsubscribe has a pale pink treatment,
  in both graph and list views. Existing labels distinguish their meaning without
  relying on colour. Primary text and metadata stay dark; warning treatment is
  retained when applicable.
- Journey email names/subjects wrap inside the available width. Modified time
  and one Actions dropdown remain visible without horizontal scrolling. At
  narrower widths the metadata moves below the name and Actions stays at the
  top of its row. Edit and Duplicate retain their original routes.
- Delete opens a modal naming the selected email, with Cancel initially focused.
  Cancel, Escape and close leave the email unchanged and restore focus to Actions.
  Confirmation invokes the original owned DELETE route. Competing submissions
  are blocked and backend ownership/reference refusals remain authoritative.

## Executed acceptance

- Exact server candidate: all 71 frontend suites / 765 tests passed, including
  the new email-menu/confirmation and terminal-node appearance suites. Server
  baked backend/deployment tests and production-runtime rehearsal passed.
- Local isolated backend: 48 email/unsubscribe tests passed (four warnings),
  covering the existing deletion/reference/ownership and unsubscribe contracts.
- Final committed-source focused UI run: 12 tests passed. vexp reported no parse
  or broken-import errors; all 21 named frontend suites were included in the full
  candidate run. No exported helper contracts were changed. Diff check clean.
- Local real API/browser fixtures: duplicate preserved body under a new ID;
  cancellation retained the unused email; explicit confirmation deleted only the
  newly created unused email; deleting the owned referenced email returned the
  expected refusal. Edit and history navigation worked. Fixtures remained manual,
  unpublished and unenrolled; their workflow node arrays were unchanged.
- Responsive browser checks at 1440, 1024, 768, 390 and 320 pixels: all action
  controls and open menus within viewport, no horizontal document overflow,
  long names/subjects wrapping. Graph/list tint checks and primary text contrast
  >= 4.5 passed; terminal Go to/unsubscribe paths have no continuation plus.
- Driver corrections are kept separate from product findings: after phone layout
  the driver needed to explicitly select Visual preview; the enrolment endpoint
  returns a list, not an object. Final read-only reconciliation verified the
  already-completed browser mutation journeys and final layout/tints without
  replaying their successful mutations. Screenshots and report remain private at
  /private/tmp/edcom-automation-polish-browser.
- Connected local Chrome: administrator -> Login as Customer for the owned
  synthetic account -> direct unpublished fixture navigation; normal graph
  rendering, Fit to view, violet Go to without a plus, readable pink unsubscribe,
  destination selector open/Cancel, responsive email rows, Actions menu, named
  delete popup, Cancel default and Escape/focus return. No draft save/publication
  or unsubscribe execution. Exited impersonation, closed its tab and restored the
  original administrator overview.
- Live Chrome: direct testing-automation navigation and hard refresh, normal
  constrained email rows, Edit/Duplicate/Delete menu, named SEMH Scorecard #1
  deletion popup and cancellation/focus return. No production delete confirmation
  was pressed. Console inspection: zero messages at the inspected point. Settled
  reload filter excluding successful 200/304: 0 / 19 requests. Closed developer
  tools and only the temporary production tab; original local login preserved.

## Deployment and recovery boundaries

Application changes are confined to three frontend files plus two test files.
Backend/API, schema, scripts, services, configuration and unversioned public
assets are unchanged. The supported routine --release-no-backup path recorded
explicit_backup_skip / backup_created=false, following the user's saved policy
for releases that do not affect the database. No migration, queue purge or
database replacement occurred; previous assets and immediate fallback retained.

Candidate extraction found zero filename/content collisions. Normal asset staging
and pre/post-switch gates passed. A separate public HTTPS verification confirmed
exact HTML/manifest and 25 runtime assets, MIME/digests, index.css/editor assets
and missing-static 404 responses. Server-public availability probe: 34 samples,
zero failures. Workstation probe: 29 samples, one two-second timeout. These are
separate vantage points, not a universal zero-downtime claim; asset verification
and live Chrome reload passed after activation. Mac left awake.

Private server evidence: /root/edcom-git/diagnostics/automation-polish-f12ff5e and
/root/edcom-git/routine-runs/f12ff5e69fdffd1dc98e1cd150af60a99f3db113.

## Local Docker cleanup

Removed exactly ten inventoried, stopped historical test containers: four from
edcom-image-library-ui-d7c3d6c7 and six from edcom-ui-acceptance-d87b8d83. They were
old fixture roles with separate data mounts, not the active development services.
Removal used explicit IDs after rechecking stopped state, without force or -v.
Four fixture data volumes were independently verified retained; no images,
networks or bind-mounted files were removed. Active EDCOM roles, preview/fallback
containers and other projects' installations were preserved. Development API,
database and browser journeys continued working after cleanup.

Private inventory and receipt: /private/tmp/edcom-local-container-cleanup-20261111.json
and /private/tmp/edcom-local-container-cleanup-complete-20261111.json.
