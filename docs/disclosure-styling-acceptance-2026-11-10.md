# Expandable section styling

Content disclosures now share a bordered, shaded full-width summary header, a
right-facing chevron that points down when open, hover feedback, and keyboard
focus styling. Shared rules cover automation journey emails/readiness, completed
setup, delivery/DMARC technical evidence, backup details and subject-test history.
The account dropdown keeps its existing menu styling. Native details/summary
semantics and expansion behaviour are retained.

Scope: three CSS files only. No API, schema, queues, email content, permissions or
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

Production activation, exact public asset verification and live browser
acceptance are pending at the time this candidate is committed. The routine
release performs an encrypted pCloud backup with independent restoration before
activation, and stages/verifies static assets before traffic changes and again
before producers resume. Final receipts remain in the private release journal.
