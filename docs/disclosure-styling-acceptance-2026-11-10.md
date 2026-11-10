# Expandable section styling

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
