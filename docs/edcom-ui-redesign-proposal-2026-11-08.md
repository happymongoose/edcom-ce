# A clearer EDCOM: proposed interface and customer experience

**Design proposal · 8 November 2026 · For discussion, not an implemented redesign**

EDCOM should feel like a well-organised workspace: familiar navigation, readable information, one obvious next action and enough room to concentrate on the email or journey being created. The underlying complexity remains available, but the interface reveals it when it becomes relevant.

The direction is inspired by the clarity and consistency of Apple's best software: restrained colour, precise alignment, useful defaults and controls that behave predictably. This is an original web application design, adapted to EDCOM's customers and administrative work.

**Start with the pictures:** [Overview](#1-overview-a-useful-starting-point) · [Email composer](#2-email-composer-one-consistent-place-to-write) · [Image library](#3-image-library-reuse-before-upload) · [Automations](#4-automations-understand-the-journey-at-a-glance) · [People](#5-people-clear-consent-and-delivery-history) · [Sending health](#6-sending-health-confidence-with-evidence)

All six images are generated concept illustrations with fictional/example content. They show the intended composition and mood; they are not screenshots of completed features. Numbers, health results and account details in them are illustrative. The written specification governs exact colours, behaviour and accessibility; a bitmap cannot establish an accessible working interface.

## The change in one page

| Today’s friction | Proposed experience |
| --- | --- |
| Features have accumulated into different page structures | One navigation system and a small set of shared page patterns |
| Email settings and editing compete for attention | A central writing canvas with a contextual inspector and a distinct review stage |
| Tabs help organise long forms, but do not explain the task | Clear task progression: write, preview, review, then send or publish |
| Repeated image uploads | A searchable image library opens first; uploading remains available |
| Formatting controls disappear during long edits | A compact toolbar remains visible within the active editor |
| Automation details obscure the sequence | A readable flow, with settings for the selected step alongside it |
| Health pages require technical interpretation | A short explanation of what happened, its effect and the next useful action |
| Administrator and customer functions feel mixed together | Explicit workspaces with visible roles and a clear way out of impersonation |

The aim is fewer decisions on each screen, without hiding important consequences.

## Research informing the proposal

Research checked on 8 November 2026. These are primary sources; the specific EDCOM choices below are our recommendations, rather than requirements imposed by those sources.

- **Apple’s Human Interface Guidelines:** consistent alignment, visible hierarchy and grouping help people understand an interface. Their current layout guidance was updated in September 2026. We apply those principles to a web workspace with a restrained number of persistent controls. [Apple: Layout](https://developer.apple.com/design/human-interface-guidelines/layout)
- **Apple’s sidebar guidance:** use the leading navigation area for stable destinations and adapt it when space is limited. EDCOM should have a short, predictable navigation list rather than a growing tree of operational details. [Apple: Sidebars](https://developer.apple.com/design/human-interface-guidelines/sidebars)
- **IBM Carbon:** substantial business applications need disciplined tables, including a consistent toolbar, row actions, filtering, selection and pagination. Its current data-table guidance was updated in September 2026. We borrow that structural discipline while using a lighter visual treatment. [Carbon: Data table](https://www.carbondesignsystem.com/building-blocks/core/components/data-table/guidelines)
- **WCAG 2.2:** accessibility must shape the working controls. The AA target-size criterion specifies 24 CSS pixels or applicable spacing/exceptions; our proposed controls are generally larger. Drag actions also need a single-pointer alternative. [W3C: Target size](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html), [W3C: Dragging movements](https://www.w3.org/WAI/WCAG22/Understanding/dragging-movements.html)
- **W3C’s focus guidance:** sticky headers and editing toolbars must not entirely conceal the focused control. We should aim to keep it fully visible. [W3C: Focus not obscured](https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum.html)
- **GOV.UK’s validation guidance:** tell people what is wrong and how to fix it, preserving their entered information. This is particularly valuable when importing contacts, configuring DNS or reviewing a send. [GOV.UK: Recover from validation errors](https://design-system.service.gov.uk/patterns/validation/)

Apple-like clarity here means careful hierarchy and consistency. Heavy glass effects, large animated surfaces and blurred backgrounds would add little to these tasks and increase rendering cost.

## A shared visual language

### Colour

Most of the interface is neutral. Blue identifies the main action and selected destination. Status colours have specific meanings and always appear with text and an appropriate icon.

| Token | Colour | Use |
| --- | --- | --- |
| Canvas | **#F6F7F9** | Main application background |
| Navigation | **#EEF1F5** | Quiet sidebar background |
| Surface | **#FFFFFF** | Editor, tables, inspector and dialogs |
| Primary text | **#17212B** | Headings, values and body copy |
| Secondary text | **#52606D** | Supporting explanations and timestamps |
| Primary action | **#2457D6** | Main button; white label |
| Primary hover | **#1B43AB** | Hover/pressed emphasis |
| Selection | **#E8EFFF** | Selected row or navigation item |
| Control border | **#7D8999** | Input boundaries where needed for recognition |
| Decorative divider | **#DEE3EA** | Nonessential separators; not the sole control boundary |
| Success | **#166534** on **#EFF8F1** | A specifically verified successful check |
| Attention | **#854D0E** on **#FFF7E6** | An issue requiring attention |
| Error | **#B42318** on **#FFF1F0** | A failed action or confirmed problem |
| Keyboard focus | **#1D4ED8** | A 3px outline with a 2px offset |

“Waiting for reports”, “Not connected” and “Not checked yet” use neutral styling. They must not look like either a confirmed fault or a successful check. A stale result says when it was last verified.

The proposed text and boundary pairs are checked in the accompanying [contrast report](images/edcom-ui-redesign-2026-11-08/contrast-checks.json). This checks selected solid-colour combinations only; it does not certify the implementation or generated artwork.

### Typography, icons and spacing

Use **Inter**, self-hosted with its licence included. Its text styles and tabular numerals suit dense interface information; it is available under the SIL Open Font License. Use weights 400, 500 and 600, with a system sans-serif fallback. Email-body fonts remain customer-controlled and independent of the application font. [Inter: official font and licence](https://rsms.me/inter/)

| Element | Proposed size / line height | Treatment |
| --- | --- | --- |
| Page title | 28 / 36px | Semibold; one title per page |
| Section title | 18 / 26px | Semibold |
| Body, forms, navigation | 15 / 22px | Regular, medium for labels |
| Supporting text | 13 / 18px | Readable secondary colour |
| Key numerical value | 28 / 36px | Tabular numerals; unit and timeframe nearby |
| Technical value | 13 / 20px | Monospace only where exact copying matters |

Avoid uppercase section headings, large blocks of bold text and faint miniature labels. Use sentence case: “Sending health”, “Send test”, “Add image”.

Use one family of simple outline icons, approximately 18–20px, with consistent stroke weight. Lucide is a suitable free choice; preserve its licence and relevant attribution notices. Icons supplement visible labels; an icon-only button needs an accessible name and a tooltip. [Lucide: official licence](https://lucide.dev/license)

Build spacing from a 4px unit: 8px within small groups, 16px between fields, 24px between related sections and 32px around desktop page content. Controls are normally 40px high, increasing to at least 44px in touch layouts. Use 8px corner radii for controls and 12px for larger surfaces. Reserve shadows for overlays; rely on spacing and subtle boundaries elsewhere.

## The application frame

On a wide display, a **240px sidebar** sits beneath a compact brand/workspace area. A **64px top bar** contains scoped search and the account menu. The page starts with a title, a short purpose statement where useful, and one dominant action.

Ordinary forms and lists use a roughly **1120px maximum content width**. Editing studios use the remaining width for the canvas and a roughly **320px inspector**. Content alignment is consistent from title to toolbar to table.

The customer navigation is:

**Overview · Emails · Automations · People · Images · Reports**

Settings and help live at the bottom. “Emails” contains broadcasts and transactional templates, with obvious labelled filters. Funnel sequences remain discoverable under Automations; migration preserves the distinction between legacy sequences and newer workflows until their behaviour can safely be unified.

The administrator explicitly switches to an **Administration** workspace:

**Customers · Sending health · Domains · Backups · Activity · Settings**

Customer reports concern their own domains and messages. Shared server/IP health belongs in administration. An impersonated session has a persistent banner naming the customer, explaining the role and offering **Return to administration**. This visibility complements server-side authorisation.

Proposed route names are illustrative information architecture, not existing route claims:

| Area | Possible future route | Primary job |
| --- | --- | --- |
| Overview | /home | Resume work or resolve the most useful next action |
| Emails | /emails | Find a draft, campaign or transactional template |
| Composer | /emails/:id/write | Edit content and message details |
| Review | /emails/:id/review | Check the consequences before sending |
| Automations | /automations/:id/build | Understand and change a journey |
| People | /people and /people/:id | Find a person and understand their status |
| Images | /images | Organise and reuse owned assets |
| Reports | /reports | Understand sending results |
| Domain setup | /settings/domains | Set up and verify an owned sending domain |
| Reporting setup | /settings/reporting | Configure DMARC reception and see progress |
| Administration | /admin/sending-health | Inspect shared delivery infrastructure |
| Recovery | /admin/backups | Distinguish backup completion from verified recovery |

Existing bookmarks, identifiers and published email/lead-magnet links must continue to work. The final route mapping needs a source inventory before implementation.

## 1. Overview: a useful starting point

![Overview concept with a quiet sidebar, one attention item, recent emails and automation activity.](images/edcom-ui-redesign-2026-11-08/01-overview.png)

The first screen answers three questions: **Is anything stopping me? What was I working on? What should I do next?**

A concise attention strip appears only for something actionable. Recent emails and automations occupy most of the screen. Each row shows its name, an explicit status, a useful date and an obvious continuation action. A small sending summary includes a timeframe; it does not turn the home page into a wall of statistics.

**Journey:** sign in → recognise the workspace → choose a recent draft → continue writing at the previous position. A new customer instead sees a short setup checklist: verify a domain, add the first audience and create an email. Completed steps collapse; optional advanced work does not block ordinary use.

**Difference:** the user lands in their work, rather than a collection of competing controls.

## 2. Email composer: one consistent place to write

![Email composer concept with a central email canvas, block palette, contextual formatting toolbar and details inspector.](images/edcom-ui-redesign-2026-11-08/02-email-composer.png)

All email types use the same visual studio. A narrow left panel offers content blocks; the email itself occupies the centre. The right inspector shows either **Email details** or the selected block’s settings.

“Write”, “Preview” and “Review” describe the task progression. The message title and save state remain visible. From-name, address, reply-to, subject and preview text use the same fields and validation wherever that message is edited. Automation emails open this composer with a clear return link to the selected step.

**Formatting:** selecting text exposes a compact toolbar pinned within the editor viewport. Scrolling a long email does not lose the selection or hide the controls. The toolbar must not cover the caret, a focused field or the email footer. Bold, links, lists and spacing retain a consistent order.

**Journey:** open a draft → edit the subject in the inspector → insert a paragraph → reuse a signature from Images → preview desktop and mobile → send a test to an allowed address → review audience and timing → explicitly send or schedule.

The review page presents:

- The actual sender and reply-to addresses, subject and sending domain.
- The audience count, exclusions and reasons; refreshed before final confirmation.
- Date, time and named timezone, including daylight-saving ambiguity checks.
- Missing personalisation values, broken/missing images and required unsubscribe information.
- A final action such as **Schedule for 10 November, 09:00 GMT** or **Send to 1,240 people**.

A test-send acknowledgement says “Queued” or “Accepted by the receiving server” when that is all we know. It must not say “Arrived in the inbox” without that evidence.

“All changes saved” appears only after server acknowledgement. While saving or offline, the label changes. Concurrent changes require a version/conflict strategy; they must not silently overwrite another editor’s work. Autosaving affects drafts, not the currently live automation version. These are implementation requirements for the future design.

## 3. Image library: reuse before upload

![Image-library concept showing searchable thumbnails, category filters, tags and a selected signature ready to insert.](images/edcom-ui-redesign-2026-11-08/03-image-library.png)

**Insert image opens the library first.** The dialog has a search field at the top, categories down the left, thumbnails in the centre and details for the selected image on the right. “Insert image” is the main action; “Upload new” is secondary.

Existing email uploads appear in **Legacy images**, preserving their old public URLs. Repeated historical signatures remain accessible initially. A later duplicate-review tool may identify identical bytes, but must not break existing emails by deleting referenced files.

**Journey:** choose Insert image → search “signature” → optionally filter category or tag → select the existing signature → add suitable alternative text for this use → insert. For a new file, upload → validate → name and categorise → insert from the same library.

Each thumbnail has a readable filename/title, dimensions and file size. The selected item shows tags and category; editing this metadata does not change the file URL. Search includes filename, title and tags. Empty search results offer “Clear filters” and “Upload new”.

Alternative text belongs to the image’s use in a particular email; an optional library default can help. Decorative images can have empty alternative text. Archiving hides an asset from ordinary selection while keeping previously sent messages intact. Destructive deletion requires reference awareness and permission.

The library is always customer-scoped. Upload limits, decoded-image validation and ownership checks remain server responsibilities.

## 4. Automations: understand the journey at a glance

![Automation-builder concept with a vertical journey, clear branches and a selected email’s inspector.](images/edcom-ui-redesign-2026-11-08/04-automation-builder.png)

The builder is a quiet canvas with a clearly labelled start, readable step cards and explicit branch labels. Each card says what happens: “Send Welcome email”, “Wait 2 days”, “If the guide link was clicked”. Clicking a card opens its inspector; editing the email opens the shared composer.

Use **Build · Activity · Settings** for genuinely different views. The header distinguishes **Live** from **Draft changes**, so editing cannot be confused with updating the running journey.

**Journey:** open a live sequence → inspect the route → select an email → edit a draft in the composer → return to the same node → review changed steps and effects on enrolled people → publish deliberately.

A sticky **Add step** affordance and step menus provide click-based insertion and movement. Dragging can remain an enhancement, with keyboard and non-drag pointer alternatives. The activity view shows why an owned test contact entered, waited, received a message, took a branch or exited.

Mandatory unsubscribe and complaint behaviour is explained as a read-only safeguard: “This journey stops if someone unsubscribes or cannot receive these emails.” It is not presented as a setting customers can disable.

Testing needs a separately scoped test journey and clear destination accounts. A convenience test must not shorten live waits, move real contacts or silently publish drafts. Legacy sequences retain their original timing and email content until an explicit migration is reviewed.

## 5. People: clear consent and delivery history

![People concept with a searchable table and a side panel explaining one person’s unsubscribe history.](images/edcom-ui-redesign-2026-11-08/05-people.png)

A single list toolbar contains search, filters and an Add/import action. Rows show name, address, sending status and a meaningful recent date. Opening a person reveals a detail panel without losing the list’s filters or scroll position.

**Sending status** combines the practical outcome of consent and delivery restrictions. The detail panel separately explains consent, address problems and complaints: a single “Subscribed” flag must not imply an address is safe to email when another restriction applies.

**Journey:** search a person → open their details → read the current reason they can or cannot receive marketing → inspect the dated consent/activity timeline → take only an authorised action. A resubscription needs new evidence; it cannot be inferred from an import or an old link. New consent does not automatically clear a complaint or hard bounce.

Use server-side pagination, accurate totals and visible sort order. Batch actions show exactly which rows are selected, whether selection extends beyond this page, and what failed. Do not represent “25 selected” as the whole filtered audience.

#### Data-table pattern: ordering, dates and horizontal space

Use the shared `ReadableTable` and `TableSortHeader` components for dense ReactTable views. Keep the column label visible, followed by two quiet up/down buttons for ascending and descending order. Each button has a minimum 28px target, a direction-specific accessible name and `aria-pressed`; the selected column also exposes `aria-sort`. Highlight the active direction with the existing selection colour. Selection-checkbox columns are not sortable.

Sort the complete filtered result on the server. Preserve the selected order while paging, and use a unique email tie-breaker so equal dates, names, empty fields or tags cannot omit or repeat contacts. Do not present an older request's results as the newly selected order. Contact-list “Added” displays the stored contact-record creation timestamp, formatted in the viewer's local time with a machine-readable timestamp and full-date tooltip.

Wide tables scroll inside their labelled, keyboard-focusable data viewport; toolbars and pagination stay outside that horizontal scroll area. Bound tall data viewports to 65vh so the horizontal scrollbar and pagination remain reachable. Preserve readable minimum widths: 300px for contact email, 220px for Added, 260px for tags, 200px for custom fields and 340px for the combined customer name/email column. Keep dense cells on one line with ellipsis and a full-value tooltip where needed. Show the small “Scroll horizontally for more columns” hint only when the data viewport overflows. This applies at desktop sizes as well as narrow screens; avoid page-wide horizontal overflow.

## 6. Sending health: confidence with evidence

![Administrator sending-health concept separating shared server health, queues, storage and domain checks with clear explanations.](images/edcom-ui-redesign-2026-11-08/06-admin-sending-health.png)

The administrator sees a short summary, current transactional/bulk queue information, storage reserve and a list of checks. Customers see the health of their own sending domains and reporting setup.

Each finding answers **What happened? What does it affect? What should I do?** Details sit behind “Show technical details”, with last checked, next check and the evidence source. Healthy results remain available without dominating the screen.

| Technical finding | Proposed visible explanation |
| --- | --- |
| No aggregate reports ingested | “No reports have arrived yet. Email providers usually send these later; we’ll check again automatically.” |
| Reporting address not verified in DNS | “Your domain is not directing reports here yet. Add this reporting address to its existing DMARC record.” |
| SMTP certificate nearing expiry | “The sending server’s security certificate expires soon. Automatic renewal is scheduled; we’ll alert you if it fails.” |
| Bulk queue growing; transactional queue clear | “A large campaign is still sending. Time-sensitive emails have their own queue.” |
| Blocklist provider not configured | “This blocklist check is not connected.” |
| Last successful check is old | “We could not refresh this check. The result below was last verified at 14:20.” |

DNS setup shows **record type, exact hostname and exact value** in separate copyable fields, plus whether an existing record should be replaced or extended. It never casually tells someone to overwrite their root SPF record. DMARC setup explains domain ownership and any external-destination authorisation, verifies the published record, then shows “Waiting for first report”. An old reporting connection stays visible during a safe handover.

Show lightweight service health separately from report collection. A configurable two-hour report poll and a five-minute small health probe are different jobs; the UI must name their purposes rather than simply displaying “Checks every five minutes”. Final schedules depend on the implemented collector and measured workload.

Recommendations can be generated from structured findings. Optional AI explanations must cite those findings and their timestamps; code still owns permissions, DNS checks, consent and external actions. No model assertion may turn “Unknown” into “Healthy” or trigger delisting.

## Reports, backups and public journeys

**Reports:** provide a readable period selector, clear units and a short explanation of each measure. “Accepted by the receiving server” is distinct from “Inbox placement”. Opens and clicks are engagement signals with limitations, not proof of a human reading every message. Charts have labelled series and an accessible table; colour is not the sole distinction.

**Backups:** keep the clearer existing task separation, expressed in the new shared visual language. Show three separate facts: last backup completed, last independent restore verified and last full host recovery tested. A successful archive upload does not make all three green. Restoration requires an explicit destination and consequence review; a stale fallback is labelled with its age.

**Lead magnets:** public signup/download pages remain simple, branded customer-facing pages without the application sidebar. A person can access a public resource independently of agreeing to future marketing. Submission, confirmation, download and optional email follow-up each have clear outcomes. Existing published links and sequence ownership are preserved.

**Settings:** organise by task—sending domains, reporting, team access and account settings—with consistent forms. Secrets are masked, never echoed back in a toast or audit detail. Connection checks produce useful errors without exposing credentials.

## Rules that make every page feel related

- **One main action per task area.** Blue means the obvious next action. Secondary actions are outlined or plain; destructive actions use explicit labels and separate placement.
- **Three shared page patterns.** A list with toolbar; a detail/form with grouped sections; an editing studio with canvas and inspector. Avoid inventing a fourth pattern for each feature.
- **Tabs change views.** Buttons perform actions. Tabs have short labels, stable order, keyboard behaviour and URL/history support where appropriate.
- **Forms have labels above fields.** Helper text explains requirements before an error. Validation preserves data, associates the message with its field and gives an error summary linking to affected fields.
- **Dialogs have a clear purpose.** Escape cancels a reversible dialog; focus is managed and returned. Closing a dialog does not discard unsaved work without explaining it.
- **Tables share alignment and density.** Names and text align left; comparable numbers align right. Dates use a consistent localised format, with the timezone explicit for scheduling.
- **Notifications describe the outcome.** “Draft saved” is transient; a failed save remains visible with Retry. Important results are available in activity history, not only a disappearing toast.
- **No unexplained blank page.** Loading, empty, filtered-empty, unavailable, denied and missing-record states have distinct messages and recovery actions.

## Responsive behaviour, accessibility and performance

At **1280px and above**, use the full sidebar and inspector. At **900–1279px**, offer a compact navigation mode and reveal the inspector on demand. Below **900px**, lists and forms become a single column; a workflow also has an accessible linear step view. Essential actions remain available without hover.

Verify 200% zoom and 320 CSS-pixel reading layouts. Wide tables or a genuinely spatial canvas may have explicitly labelled local scrolling; ordinary forms should not require page-wide horizontal scrolling.

Target WCAG 2.2 AA through actual implementation testing: contrast, names and labels, landmarks, heading order, keyboard navigation, dialog focus, error recovery and screen-reader announcements. Our 3px focus outline is a proposed design choice, not a claim that WCAG AA mandates that exact thickness. Sticky editing controls should keep the focused item fully visible.

Respect reduced-motion preferences. Use brief, purposeful transitions; avoid animated backgrounds, bouncing status cards and continuously moving skeletons.

Given the Mac’s memory problems, performance is part of the design:

- Mount one active editor, not several hidden editors behind tabs.
- Load library thumbnails, rather than full-size originals for every card.
- Paginate large lists on the server and bound returned records.
- Debounce and cancel stale searches.
- Pause optional polling in hidden views and avoid overlapping requests.
- Clean up editors, listeners, object URLs and timers when navigating away.
- Measure memory over repeated real journeys, not just the first page load.

Set numerical performance budgets after measuring the existing application on representative hardware. A release should demonstrate bounded memory after twenty repeated composer/library/automation journeys; page unload must release editor resources.

## A staged path to implementation

| Stage | Deliverable | Acceptance before widening rollout |
| --- | --- | --- |
| 1. Foundation | Tokens, typography, navigation, shared controls; Overview and one real list | Admin/customer journeys, actual record assertions, narrow layout, keyboard and permission checks |
| 2. Email workspace | Shared composer, review flow, library integration and floating toolbar | Existing email round-trips, long edits, image reuse, real owned test deliveries and unsubscribe checks |
| 3. Journeys and people | Automation canvas/list view, contact details and consent timeline | Existing sequences unchanged; branch/wait/re-entry/suppression tests with owned accounts |
| 4. Operations | Plain-English health, reporting, setup, backups and activity | Unknown/stale/failure states; real DNS/reception checks; independently restored backup evidence |
| 5. Consolidation | Remaining screens, help, responsive polish and obsolete UI retirement | Deep-link compatibility, cross-role regression, accessibility and repeated-navigation memory checks |

Introduce the shell behind a controlled rollout and migrate complete journeys, not isolated decorative fragments. Preserve current functionality and a reversible fallback while comparing results. The design does not require replacing the application framework or email engine.

### The practical acceptance checklist

Before declaring a redesigned journey ready:

1. Verify it using independently expected account data, including empty and large accounts.
2. Navigate it in connected Chrome as both an administrator and a customer, including hard refresh and direct links.
3. Save, leave, return and independently verify the persisted state.
4. Exercise validation, permission denial, session expiry, connection failure, concurrent edits and recovery.
5. Test long names, large audiences, zero results, duplicate images, archived references and ambiguous schedule times.
6. Check keyboard/screen-reader behaviour, zoom, narrow screens, contrast and relevant console/network failures.
7. For message-affecting work, send to owned test accounts and inspect the actual received content, links, sender, personalisation and suppression outcomes.
8. Repeat the changed journey after a fix; record remaining limitations honestly.

## What to decide after reviewing the mockups

The proposal is concrete enough to discuss without more account access or credentials. The next useful decision is whether this visual direction feels right, particularly the lighter navigation, shared email studio and inspector-based automation builder.

If approved, first build a working vertical slice: **find an email → edit it → reuse an image → preview → send a test → verify the received message**. That is a better proof of the redesign than reskinning every route before validating the customer experience.

## Files and provenance

The six PNGs are local to this document, so it can be read offline in a Markdown preview. [Asset provenance](images/edcom-ui-redesign-2026-11-08/provenance.json) records the generation prompts, revisions, dimensions and file hashes. The [contrast checks](images/edcom-ui-redesign-2026-11-08/contrast-checks.json) record the selected palette calculations.

No customer credentials, private message content or signed email URLs are included. No application UI code has been changed to implement this proposal.
