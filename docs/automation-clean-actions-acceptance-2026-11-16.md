# Automation Save and Publish state

16 November 2026. Implemented and accepted locally, then deployed in `7fc732d` after the owner explicitly included this work in the coordinated release.

Save and Save and Close are disabled when the editable payload matches the last successful load/save. Reverting an edit returns to clean state. Failed saves remain retryable; edits made during an earlier save are retained. Change comparison is an opt-in LoadSave option used by the automation editor, preserving the other editors' existing dirty-state behaviour.

Publish is disabled when there is neither a local edit nor an unpublished saved definition/email revision. A response-only `publication_pending` flag on automation GET/PATCH uses the actual publication normalizer, including provider defaults, exit/reply configuration and email draft revisions. It is not stored in the automation or accepted in a save payload. Invalid drafts stay loadable/reviewable. Name-only changes are applied by Save and need no new execution revision. Email import refreshes publication state without reloading over unsaved workflow edits. Pausing remains a separate action.

Final validation:

- 527 isolated backend tests passed, including new API state checks for empty/new drafts, publication, edit/revert, name/pause metadata, entry/reentry/exit/reply configuration, email-only revisions, invalid drafts and unchanged ownership checks. Broader publication, execution, delivery, consent and contact/funnel regressions passed with fake delivery.
- 934 frontend tests passed across 86 suites. The directly affected five-suite run passed 100 checks. Tests cover no-op submit, edit/revert, saved unpublished drafts, successful/failed/in-flight saves, publication reload, metadata-only saves and imports preserving local edits.
- Actual Chrome used a dedicated local zero-contact automation in the existing disabled fixture account. Both buttons were disabled initially; changing a wait enabled both; reverting it disabled both. Saving the two-day wait disabled Save and left Publish enabled. Publishing this fixture advanced it to revision two and disabled both controls; hard reload retained that state. Independent database readback confirmed both saved and published wait values and zero enrolments.
- Browser network inspection showed zero failed/non-success requests among 23 after reload. Console inspection found the existing webpack unload-permissions-policy violation and an extension runtime connection error. An introduced lint warning was corrected; the clean reload had no application exception or new lint warning.
- Four task-owned empty fixtures, including setup attempts, were archived through the local API. They had no enrolments or emails. Automatic processing remains disabled, and local workers/scheduler were not started. The review tab alone was closed; user production tabs/drafts were preserved.
- Initial test fixture errors (incomplete duration/manual-entry setup), a shared-fixture notification-event assumption in an alternate suite order, and timeouts during concurrent heavy frontend/backend runs were retained in the initial logs. The corrected final backend suite and sequential full frontend rerun passed without increasing timeouts or weakening assertions.
- `git diff --check` passed. vexp still points to Beacon and supplies no EDCOM verification; the EDCOM Docker checks above are authoritative. No migration was added for this feature.

Workstation logs: `/private/tmp/edcom-clean-actions-backend-final.log`, `/private/tmp/edcom-clean-actions-frontend-final.log`, `/private/tmp/edcom-clean-actions-focused-frontend2.log`.

The initial local acceptance above performed no deployment, real email, production contact mutation or production automation edit/publication. The later coordinated release deployed this feature and the funnel migration after fresh owner authorisation. See `docs/funnel-cancellation-deployment-2026-11-16.md`: exact server tests/assets passed, and read-only production Chrome confirmed both controls disabled on a clean published workflow.
