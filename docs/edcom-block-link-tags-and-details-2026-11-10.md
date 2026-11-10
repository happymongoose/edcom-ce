# Block editor link actions and full-width email details

Owner-authorised implementation and live deployment, 10 November 2026. Leave the Mac awake. No campaign publication, real email dispatch, experiment activation or customer-tag mutation is part of acceptance.

## Change and compatibility

The block-based editor (`type: ""`) now supports optional add/remove click tags for text, image and button links. It shares the existing tag parser and compiled `data-edcom-add-tags` / `data-edcom-remove-tags` contract with the separate WYSIWYG editor. Draft link entities or part properties retain the rules; exported HTML escapes the attribute values. Cancel, empty actions, existing untagged links, colours, underline and unsubscribe tokens retain their original paths. Invalid/conflicting rules cannot close the dialog or commit a link. Unsubscribe links cannot carry click-tag actions. Web-form links do not gain email click actions.

The studio has three separate full-width tabs: Write, Preview and Email details. Hidden panels remain mounted so content, editor history and pending edits survive switching. Hidden-field validation reveals the details panel. Keyboard selection, selected-tab state and tab/panel associations are explicit. The shared component applies to its existing email contexts without changing their save or publication contracts.

This corrects an acceptance gap: the earlier “every classic editor” browser fixture used `type: "wysiwyg"` in several email contexts, rather than exercising both WYSIWYG and block-based formats.

No API, schema, queue, authentication, consent or delivery-processing code changes. Existing compiled links and their receipts remain unchanged. New block-link rules use the existing bounded, account-scoped server implementation. A code rollback keeps old rendering and stored extra metadata compatible. Public `index.css`, editor runtime dependencies and other unversioned assets are unchanged; new application JS/CSS bundles are immutable.

## Verification record

- Focused component regressions: 34 passed initially, covering text Draft round-trip/export/undo, image/button HTML, normal-call compatibility, validation and mounted-panel preservation.
- Local synthetic browser: full-width details and subject fields at 1600, 1366, 768 and 390 pixels; actual selected-text link dialog; add/remove rule edit; overlap validation; short/mobile dialog footer; save, independent API readback and hard reload; unpublished automation. No console errors or failed requests in the initial text-link journey.
- Additional image/button browser, complete frontend/backend suites, immutable candidate asset rehearsal, live deployment and connected Chrome acceptance: pending at preparation. Final evidence will be recorded below after execution.

## Release evidence

Pending. Preserve unrelated untracked documentation in the main checkout; release from a clean linked worktree. Use the standard backed-up release path, exact-baseline compatibility review, public HTTPS asset checks before/after activation, then actual connected Chrome acceptance on an owned unpublished fixture. Keep the user's working email unchanged.
