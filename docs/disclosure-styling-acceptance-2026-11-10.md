# Expandable section styling

Status: deployed and live browser acceptance completed. Application commit
27d3e74e07b2986cc5b5c3a6ffdffb81971b5477, version
1.20261110.214825.29a1682e8c46. Handover completed 21:56:08 UTC on 10 November.

Content disclosures now share a bordered, shaded full-width summary header, a
right-facing chevron that points down when open, hover feedback, and keyboard
focus styling and an "Expand or collapse this section" hover hint. Shared rules cover automation journey emails/readiness, completed
setup, delivery/DMARC technical evidence, backup details and subject-test history.
The account dropdown keeps its existing menu styling. Native details/summary
semantics and expansion behaviour are retained.

Scope: three CSS files plus summary title attributes in six containers. No API, schema, queues, email content, permissions or
unversioned public assets change relative to production application 0177a7a.

Local acceptance:

- Docker frontend: four impacted suites, 39 tests passed.
- Docker Chromium: real local customer login; automation and overview at 1440
  and 390 pixels; six disclosure checks passed for click, Enter, Space, focus
  ring, closed/open chevrons and header styling. No horizontal page overflow or
  JavaScript errors. Private evidence: /private/tmp/edcom-disclosure-check.
- Connected Chrome: administrator selected the owned synthetic customer using
  Login as Customer; direct automation navigation, closed/open appearance and
  Journey emails expansion confirmed. Create Email becomes visible on expansion.
- Phone screenshot reviewed: the long readiness heading wraps within its header
  and retains a separate chevron and focus outline.
- git diff --check passed. vexp verify_done reported no parse/import errors and
  the four named impacted suites were run.

The first candidate (61beb59) passed server release tests/runtime rehearsal but
stopped before traffic switching: its unchanged JavaScript bundle filename had a
different source map after CSS edits. The collision guard correctly refused to
overwrite the retained map. Failed receipts and old assets are preserved.
Adding the useful shared hover hint also gives the bundle and map distinct names;
the guard is unchanged and all gates must pass again on the revised candidate.

The user explicitly requested no fresh backup for releases that do not affect
the database. This presentation-only release uses the supported routine
--release-no-backup path. Static assets must still be staged and verified before
traffic changes and again before producers resume. Production activation, exact
public asset verification and live browser acceptance remain pending at commit.
Final receipts remain in the private release journal.

## Completed release evidence

- Revised local candidate: 18 impacted frontend suites / 388 tests passed; 112
  additional isolated backend impact tests passed (four warnings). The candidate
  passed the six desktop/mobile disclosure checks again.
- Server exact-image release checks, runtime rehearsal and all 69 frontend
  suites / 757 tests passed. Exact source review confirmed six JSX files differ
  from production only by summary title attributes; API, schema, scripts,
  services, configuration and client/public are unchanged.
- The extracted final candidate had zero retained filename/content collisions.
  Normal staging and pre/post-switch asset gates passed. A separate public HTTPS
  verification checked 25 runtime assets, exact HTML/manifest, MIME and content
  digests, including editor assets/index.css; missing static paths returned 404.
- Routine deployment completed with explicit_backup_skip and backup_created=false.
  No migration, database replacement, queue purge, acceptance send, or customer
  content/consent mutation occurred. Previous hashes/fallback and the first
  failed attempt remain retained.
- Connected Chrome: direct navigation and hard refresh of the existing named
  testing automation; closed/open header appearance, chevrons, focus treatment,
  mouse/Enter/Space operation, Create Email menu and Copy existing email entry;
  readiness expansion; Overview completed-setup expansion with matching visual
  treatment; history navigation back. Original test journey still displays 21
  steps. No Save/Publish/create/edit/delete action was submitted. Temporary
  review tabs and developer tools were closed, leaving original tabs intact.
- Live Network panel after reload: zero requests excluding successful 200/304,
  out of 19 recorded requests. Console inspection showed the previously observed
  extension-messaging runtime.lastError; no product exception was surfaced.
  This is not a claim of an entirely empty native Chrome console.
- Server-public availability probe: 76 samples, zero failures. Workstation
  probe: 52 samples, four intermittent two-second timeouts. These are separate
  vantage points, not a universal zero-downtime claim. Five subsequent fresh
  workstation HTTPS requests all returned 200 (0.16–1.61 seconds).
- Private final receipts: /root/edcom-git/diagnostics/disclosure-27d3e74 and
  /root/edcom-git/routine-runs/27d3e74e07b2986cc5b5c3a6ffdffb81971b5477.
