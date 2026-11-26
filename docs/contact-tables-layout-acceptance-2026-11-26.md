# Contact table and reply-path layout acceptance

Candidate follows production 64dcd82c0cd4184a4d4a817c570caa786011ba53.

## Behaviour

Contact search displays the contact record's stored creation timestamp as Added, rather than a custom profile field or the date of its latest edit. Every displayed data column has explicit ascending and descending controls. Numeric date ordering and stable email tie-breakers preserve pagination across equal values. Legacy callers retain their response shape and Celery task argument counts; enhanced clients wait for every shard to support the new metadata during a rolling release.

Contacts and administration customer tables retain readable column widths and scroll within their own viewport. Pagination remains outside that viewport. The shared pattern is documented in the UI design proposal.

Additional-path sections override the global section padding that clipped cards. Connected nodes already supplying an insertion control no longer gain a duplicate control before Exit; standalone exits retain an insertion control. Automation graph and settings are not rewritten.

## Local evidence

- Docker: 40 affected frontend suites, 664 tests passed before the final custom-field label regression; the final two table suites passed all 8 tests.
- Docker: 20 backend tests passed, covering real PostgreSQL creation metadata, legacy task contracts, multi-shard ascending/descending pagination, equal dates, missing/custom fields and existing list operations.
- Chrome: an owned 137-contact invalid-address fixture returned all 137 unique contacts in the independently expected date order over three pages; Previous, ascending order, dotted custom fields and filtered search matched expected records.
- Chrome: both tables scrolled horizontally with readable columns and stationary pagination. Administration and impersonated customer journeys were checked, including return to administration.
- Chrome: owned draft reply graph showed the complete card border, one insertion control between its enrolment node and exit, and the standalone exit control. No save or publication occurred. Company processing remained disabled.
- Console contained browser-extension connection errors and an unload permissions-policy warning; these are recorded separately from application acceptance.

## Release gates

Exact server candidate build, baked tests, compatibility review, static asset verification and live Chrome acceptance remain required before declaring deployment complete. This change has no migrations or startup business-data transformations: the changed backend path reads contact records and retains the existing asynchronous result-cache lifecycle. The no-backup release path is appropriate only with that scope confirmed in the exact candidate review; recovery assets remain retained.
