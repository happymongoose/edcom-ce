# Laptop classic editor and automation cloning — 10 November 2026

Local implementation and browser checks passed. Immutable-image, server and live Chrome gates remain open until recorded below. The owner explicitly requested uploading both changes without a new data backup; this is a code-only, unchanged-schema release. Existing recovery assets remain retained.

## Behaviour

- Laptop-sized classic editor workspaces use the available canvas width. The details inspector collapses below a 1480px viewport or when its actual container is narrower than 1120px, and remains available through Email details. Desktop workspaces retain the side inspector. The Write/Preview/details switcher no longer overlaps the sticky save bar. Resizing and inspector toggles preserve the same editor and content.
- Automations list Actions includes Clone automation. It opens an independently named unpublished draft, copying the latest saved workflow and email drafts. Email references, including nested conditions, point to newly owned copies. Self-targeting automation references point to the copy; external automation targets remain unchanged. Branch and Go to references remain internally consistent. Publication decisions, contacts/enrolments, run/event history and active subject experiments are not copied. The original is unchanged. Pending repeat clicks are blocked; failures keep the list available; leaving the page prevents late navigation.

## Executed checks

- Focused real-database Docker clone/email suite: 48 passed. Covers ownership denial, empty/legacy workflows, long names, concurrent naming, latest email drafts, nested email references, source independence and atomic rollback.
- Complete frontend Docker suite: 708 passed across 63 suites, 71.954 seconds.
- Actual Docker Chromium: all four classic contexts (bulk, funnel, automation, transactional) at ten viewport sizes spanning 390–1600px and 580–900px heights. Forty checks passed for page overflow, available canvas width, details toggling, unchanged mounted iframe/content and reachable toolbar/link-dialog actions. Screenshots are private under `/private/tmp/edcom-laptop-clone-browser`.
- Actual Clone automation list action, new-workflow navigation, independent API readback of separate email IDs, zero enrolments, unchanged source and hard reload passed. The first helper expected a paginated enrolment object, but this endpoint returns a list; that failed helper attempt is retained and the final assertion requires an empty list.
- Before/after geometry and PNGs at seven breakpoint widths show the original 550–600px laptop canvas and wrapped toolbar reclaiming the full workspace width. Source-map/legacy form diagnostics from earlier acceptance are not silently reclassified as fixed by this layout change.

## Remaining release gates

Complete backend/security suite, exact immutable frontend rehearsal and affected browser checks, server baked-image regressions and runtime checks, explicit no-new-backup routine release with public asset checks, connected Chrome laptop/clone acceptance and independent live readback. No production sends or activation of cloned automations are required.
