# Editor quality-of-life fixes — 12 November 2026

Deployed and accepted in connected Chrome. Code commit `44078d4de760b5d7e258005f181fbc315d9707d2`, release `1.20261112.135249.88ecbabaff0e`, activated at 13:59:55 UTC. The supported `--release-no-backup` workflow completed at 14:00:16 UTC. No new backup was created, as explicitly requested.

## Behaviour

- Automation email nodes: Edit email draft validates and commits the current node configuration, then uses the existing automation save-and-navigate flow. Changed email selections no longer require a separate Save/reopen cycle. Canonical-node conflicts prevent navigation; existing save failure handling remains in place.
- Classic block editor: a caret or partial selection within one link opens that link's existing settings and edits its entire contiguous range. Mixed linked/plain text and selections crossing different link entities are ignored. Plain text selections still support creating links. Existing click tags and rendering/export paths are retained.
- Classic text selection: a mouse release outside the originating Draft editor no longer selects another email component. Previously, the synthesized click selected the component under the mouse and removed the text toolbar. The viewer now stops that click before component-selection handlers run. Ordinary component clicks retain their normal path.

Only two frontend implementation files and their two test files changed. No backend, schema, migrations, startup code, queue, transport, storage or consent behaviour changed. The release review established that deployment introduces no database data mutations; explicit editor saves still use the existing APIs.

## Executed automated checks

- Local EDCOM client Docker: 46 focused editor tests passed; full frontend run passed 776 tests in 71 suites.
- `vexp verify_done`: no broken imports or parse errors; all 17 identified impacted test files were covered by the full frontend run. The unchanged Automation dependent retains its existing save-before-navigation method.
- `git diff --check` passed.
- Server exact-image receipts passed baked backend regressions, transactional regressions, release tooling, deployment tooling and the full frontend suite (776 tests / 71 suites).
- Isolated runtime receipt passed production bootstrap, callback boundary, scheduler conversion, routing with workers off/on and the approved migration entrypoint, using synthetic data only.
- The guarded workflow staged immutable assets while retaining previous assets, verified the candidate and public frontend before producer resumption, and completed activation. An independent post-activation `verify_public` repetition verified all 25 runtime assets, including manifest/editor assets, MIME types and content digests; missing static assets returned 404.
- Availability: server public HTTPS probe 33 samples, zero failures; independent workstation probe 27 samples, zero failures. These observations cover the release window, not a claim of unlimited availability.

## Actual Chrome acceptance

Local development: administrator → synthetic customer impersonation → owned unpublished automation. Changed its email selection and clicked Edit once; saw Automation saved and the selected email route. Independent database readback confirmed the changed node. In an owned block-editor fixture, opened a link from a caret and partial selection, changed its URL, retained add/remove click tags, and verified persistence through refresh and independent database readback. Mixed plain/link selection disabled the action. A drag onto the following image reproduced toolbar loss before the fix and retained the text toolbar after the fix. Normal placeholder image rendering was checked separately.

Production: used the existing `UI acceptance — block link tags — 10 Nov 2026 (unpublished)` fixture, independently confirmed to be a draft with zero enrolments. After a hard refresh of the deployed frontend:

1. Changed step 1 from email 1 to email 2, clicked Edit, saw Automation saved, and reached email 2 with the expected step return parameter. Independent database readback confirmed the replacement. Returned to the step and restored email 1 through the same flow.
2. A cursor inside the existing tracked link opened its correct URL and retained both existing click-tag settings. Selecting only part of the link opened the same settings. Extending selection into preceding plain text disabled Add or edit link. Dialogs were cancelled, preserving email content.
3. Dragged a real text selection past the text boundary onto the following component. Chrome retained the selected text and the text formatting toolbar. Normal images, typography and sticky toolbar were visibly rendered in the fixture.
4. A fresh production network capture contained 31 requests with no status other than 200/304. The production console showed zero messages when inspected after the journeys. Chrome separately showed 21 possible-improvement Issues; these were not audited as part of these focused changes. Local Chrome showed an existing permissions-policy warning about an unload handler.

Final independent production readback: workflow nodes matched their pre-test SHA-256 `9ddaa643f5f20ca461f9ec465cbb40165d33f26a827c03b709eb1c5f959cd7ec`; email parts matched their pre-test SHA-256 `136472a38b9d750db2bfc2d0b861cbfad757a617a88a97106be5de672491d862`. The fixture remained draft/unpublished with zero enrolments. No test email was sent, no automation was published and no customer contact/subscription state was changed.

## Recovery and evidence boundaries

Previous release `f12ff5e69fdffd1dc98e1cd150af60a99f3db113` and its frontend are retained by the release workflow. No migration ran, database was replaced or queue was purged. A real rollback was not exercised for this UI release. Existing unrelated reports were preserved.

The browser tab connector failed with a `timeoutMs` error; native connected Chrome controls provided the actual journeys and DevTools inspection. The older upload wrapper encountered an SSH control-path length limit before pushing; native Git uploaded the pinned commit, followed by the installed guarded routine release. Failed diagnostic attempts were retained, not treated as acceptance evidence.

Server receipts are under `/root/edcom-git/routine-runs/44078d4de760b5d7e258005f181fbc315d9707d2` and the candidate's `.build/git-control` directory. The exact-baseline review is under `/root/edcom-git/release-reviews/44078d4de760b5d7e258005f181fbc315d9707d2.json`, with supporting evidence under `/root/edcom-git/diagnostics/editor-qol-44078d4`. The workstation probe is retained under the clean release worktree's `.build/routine-client-probes` directory.
