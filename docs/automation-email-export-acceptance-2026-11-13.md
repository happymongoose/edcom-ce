# Automation email Markdown export — 13 November 2026

Status: implemented and accepted locally; exact-candidate live release pending.

## Behaviour

Automation → Build → Automation emails → **Export emails (Markdown)** downloads one UTF-8 Markdown file. Archived automations offer the same export directly on their overview, without restoring or resuming them. It reads saved automation and email drafts, so the adjacent guidance asks the user to save edits first. It exports both Used and Not used sections; draft workflow references come first, published-only references follow, then unused emails sort by name. Repeated references export a message once and list every reference. Unavailable referenced IDs are explicit.

Each message includes ID/name, step references, delivery service, sender/From/Reply-To, route setting, preheader, reply settings/tags, saved subject and every subject-test variant, including historical tests and send/hour limits. It identifies saved email-draft and published revisions. It does not infer provider credentials or replace template variables with contact data. EDCOM account-route names/configuration are not fetched; an unspecified route is described as the account-configured route.

Bodies convert headings, paragraphs, emphasis, lists, links/buttons and images into readable Markdown. Raw/WYSIWYG and BeeFree HTML, and legacy blocks including Draft.js text, buttons, images and columns are supported. Arbitrary HTML layouts/styles may not survive Markdown conversion, so every email retains its saved HTML or block/Beefree JSON in a safe fenced section. A differing other saved body/source is included separately. It is labelled Published only when the email is referenced by a published send step; otherwise Earlier saved avoids implying that an unpublished email was live. A stored plain-text alternative is included when present. Source is documentation, not a round-trip import format.

HTML is parsed inside an inert template and never inserted into the live page. Readable output omits script/style/iframe content and avoids clickable unsafe URL schemes. Exact saved source is retained as fenced text. Filenames discard path/control characters and include the automation ID. Only an explicit set of email metadata/body fields is exported; contact history, credentials and provider configuration are excluded.

The component uses existing authenticated, account-scoped GET APIs only. It fetches saved draft and live email lists plus subject experiments, bounding experiment fetches to four at a time. A failed request prevents the entire download; no incomplete file is presented as a success. Navigating away prevents a late download. Existing ownership guards remain authoritative; there is no new backend route or write path.

## Verification

- New focused suite: nine tests for ordering/deduplication, missing references, subject variants, metadata, all body formats, live/draft differences, variables, Unicode, safe filenames/fences, inert conversion, saved GET-only requests and loading/failure/success states. Final targeted export/save-reminder run passed 24 checks. Final complete local frontend run passed 80 suites / 871 tests; the exact release server repeats the full suite.
- Real native Chrome downloaded the existing five-email local fixture, then an owned three-email fixture containing raw HTML, BeeFree, legacy rich text/button, two subjects, Unicode and differing saved/live bodies. Downloaded file contents were read and checked independently against the intended fixture. This exposed an unused default rawText fallback in legacy documents; it was fixed to export actual legacy blocks and covered by regression.
- Real Chrome additionally downloaded the archived comprehensive fixture without restoring it; accurate Earlier saved labels avoided implying an unpublished email was live. Its archived overview spacing and explanatory copy were reviewed.
- Real empty-automation download contained both empty sections and no fabricated messages. The full download included the actual 2000-send/2000-hour test configuration. Chrome’s 375×667 iPhone SE preview showed readable guidance, separated controls and no horizontal clipping.
- Real DevTools offline emulation produced the clear no-download error and no partial file. Closing DevTools initially disabled emulation, so that first attempt succeeded and is not counted as error-state proof. A second attempt kept DevTools open, observed ERR_INTERNET_DISCONNECTED, displayed the error and produced no file. Normal network access was restored afterward.
- Normal local fixture login over HTTP: owned automation returned 200; other-account automation and both live/draft email collection APIs returned 403. No credentials/tokens were printed or saved in the report.
- Independent before/after digest of owned automation, email/draft and subject-test documents remained identical after downloads; enrolment, step-run and subject-send counts were all zero. The fixture was never published and no real recipients were contacted.
- Local dev console exposed an unnecessary regex escape warning; corrected and focused tests repeated. Dev HMR policy warnings are separate from production acceptance.

## Remaining release checks

Exact candidate server build/runtime suite, staged public immutable asset checks, supported no-backup activation (frontend only), post-activation public/browser download verification and owned fixture archival. Live email sends are unnecessary for a read-only download.
