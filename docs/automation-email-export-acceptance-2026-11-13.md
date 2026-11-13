# Automation email Markdown export — 13 November 2026

Status: deployed and accepted locally and in live Chrome as `76b5fc8747e7eca46b162846775f42c970be6dd4`.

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

## Completed release and live acceptance

Final version `1.20261113.093844.01c9e81d45a4` activated at 09:45:44 UTC on 13 November; server-owned release phase is complete, including background handover. Exact server frontend: 80 suites / 871 tests passed, plus backend and isolated migrated-runtime checks. Earlier candidate `52516757a28718cb2bf247af3f3ff2f081cc58d8` passed build checks but was not activated; the final candidate adds archived export and precise body-version labels.

Before activation, candidate assets were extracted by immutable image ID, validated and merged into the sole inventoried shared static mount with symlink/collision guards, preserving old files. Public HTTPS checks matched all 23 pre-activation runtime resources excluding the two traffic-specific HTML/manifest files, including MIME and digests. Seven missing-asset paths returned 404. After activation, all 25 runtime files including exact HTML/manifest passed public verification; 21 previous static runtime hashes remained retrievable unchanged. Receipts: server diagnostics `export-76b5fc8-prestage.json` and routine run `final-public-assets.json`.

Live Chrome hard-refreshed the archived Original automation and downloaded a 503,926-byte Markdown file containing all seven authoritative email IDs exactly once and six subject variants, with no conversion errors. Independent before/after hashes of the actual production automation and saved email/draft data matched exactly; archive status and configuration were preserved. No Restore, Publish or Send action was used. The useful Original export remains in the user's Downloads folder; owned local test downloads were retained privately instead of cluttering Downloads.

Final production page load: 20 requests, all 200/304, and Console showed zero messages. This is scoped page-load evidence, not every possible browser state. Server availability: 38 samples, zero failures. Independent Mac probe: 30 samples, two two-second timeouts (HTTP 000); cause not established. Zero interruption from every vantage is not claimed.

The supported no-backup release changed only frontend code and documentation. No migration, database replacement, queue purge or live email send was performed. Both owned local export fixtures are archived, never published/enrolled, with history retained. The six earlier picker/count fixtures were separately archived. The existing Original automation stays archived; this export did not restore it.

## Remaining limits

Markdown cannot reproduce arbitrary email table layouts, styling or unknown legacy block types exactly. Saved source is retained for fidelity and the file is not an import/round-trip format. This export uses saved content; it does not capture unsaved editor changes. Existing broader UI/service coverage limits are recorded in `edcom-final-ui-acceptance-2026-11-13.md`; this feature does not certify unavailable local server-policy, backup, monitoring or external BeeFree canvas states. Wider recipient-provider mail tests are outside this read-only download change.
