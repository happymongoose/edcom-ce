# Customer Postmark and ntfy connections and automation actions

Prepared 10 November 2026. Status: stage 1 deployed and browser acceptance completed on 10 November; stage 2 is deployed and its required engineering, recovery, asset, live worker and browser acceptance checks are complete. Customer credentials have been entered; authentication and explicitly authorised diagnostic delivery succeeded for both providers, and the owner confirmed both arrivals with the email in Inbox. Owner requests two separately delivered stages. The additional Unsubscribe contact node and Edit email draft spacing fix are bundled with stage 1. Preserve unrelated documentation. Release evidence is in [stage 1 acceptance](customer-connections-stage1-acceptance-2026-11-10.md).

## Outcome and scope

Customers can save their own Postmark SMTP and ntfy credentials in EDCOM. A later automation release lets a Send email step explicitly use that customer's Postmark connection, and adds a Send ntfy notification step. Credentials are never shared between customers or embedded in automation definitions.

Beacon members already adds the `logged_in` contact tag on first login. Use the existing tag condition and, where appropriate, exit rule. Do not build another login integration. A historical first-login tag establishes that a contact has logged in at least once; it does not establish that they used a particular newly issued login invitation. The initial requested journey uses that existing meaning.

Example: enrol an eligible contact after their login email; wait; check `logged_in`; exit if present; otherwise send an appropriate Postmark account-access reminder. Existing automation-email click conditions do not establish whether a separate transactional login message was clicked. Do not silently claim cross-transactional-message click support. If that extra condition is wanted later, scope it separately or use an existing authoritative tag from that link.

ntfy initially means a notification to the customer's configured team/topic. Per-contact device subscriptions and recipient-specific ntfy credentials are outside this scope. No automatic external alert is sent merely by saving a connection or publishing an automation.

## Decisions and stage boundaries

- Stage 1 is a complete separately tested/deployed customer connection-settings release. Provider transport actions remain stage 2; the separately requested Unsubscribe contact action is included in stage 1.
- Customers enter secrets in EDCOM after stage 1. Never request credentials in chat, Git, screenshots or issue descriptions.
- Stage 2 follows stage 1 acceptance and credential entry. Implement both automation actions, then validate with disposable transport fixtures and explicitly identified owned live test destinations before activation of a real journey.
- Approved ntfy support: ntfy.sh and publicly reachable self-hosted HTTPS servers; access-token and username/password authentication. Owner confirmed both server types and both authentication options.
- Start with one connection per provider per customer, with a stable connection ID. The API design must not require credentials to be copied into each step; later multiple named connections can be added without changing this boundary.
- Postmark transactional SMTP defaults to smtp.postmarkapp.com:587 with certificate-verified STARTTLS. Credentials may be stream-specific SMTP Access Key/Secret Key or supported server-token credentials. Preserve an explicit stream identifier where needed. Do not expose an arbitrary generic SMTP relay through this feature.
- ntfy stores an HTTPS server URL, auth mode and credentials, with an optional default topic. Each notification step selects a topic explicitly or uses that default. No unauthenticated mode initially.
- Stage 1 validates and stores settings, showing Saved / Not yet verified. Saving does not prove provider acceptance, sender authorization or topic publish permission. SMTP authentication checks and explicit live test sends belong to the transport/acceptance work; a read-only ntfy account response alone is not publish-permission proof.

## Source findings

- `api/automations.py::_automation_execution_route` currently selects exactly one assigned published postal route. Existing send steps have no customer Postmark override.
- `api/shared/send.py::send_backend_mail` already selects multiple backend types, including SMTP relays, under route ownership. Legacy and modern callers must retain their original contract. Reuse rendering/identity concepts, not an unsafe global route or credential override.
- `api/backends.py::SMTPRelays` and `SMTPRelay` are administrator-only infrastructure controls. Keep them separate from customer-owned connections.
- `api/dmarc_mailbox.py` demonstrates authenticated encryption, restrictive key-file access and owner/context binding. New connection secrets need equivalent protection, without coupling transport credentials to the DMARC mailbox domain.
- Workspace settings/navigation and `Routes.js` are the intended frontend integration points. Existing session and impersonation behavior must be preserved.

## Stage 1 — customer connection settings

### Backend and storage

1. Add an additive migration for a customer-connections table: stable ID, owner CID, provider, revision, public configuration, encrypted secret envelope and timestamps. Enforce provider allowlist and one active record per owner/provider in the database. No destructive migration or plaintext credential fields.
2. Run only this intended migration locally through project Docker and verify table/constraints/indexes and migration receipt. Register it in the normal migration runner. Verify a second application does not lose saved data.
3. Introduce dedicated authenticated secret encryption with a root-controlled key file mounted for the exact API/worker roles that need it. Bind ciphertext to owner, connection ID, provider and relevant destination/auth context. Fail closed for missing/malformed/unsafe keys or tampered/context-mismatched ciphertext. Do not silently create a different key at container start.
4. Provision the production key through existing private deployment procedures. Include it in encrypted recovery coverage and independently prove that restored key plus restored rows decrypt a disposable credential. Never print the key, plaintext or full ciphertext in reports. Retain the key across code rollback.
5. Add customer-scoped read/save/update/remove endpoints. Derive owner from the authenticated session, never a supplied CID. Deny administrator-without-impersonation and unsupported API-key routes. Follow the project's established mutation/session protections.
6. Return only public fields, revision, configured flags and safe timestamps. Secrets are write-only. An omitted secret preserves it; an explicitly supplied nonempty value replaces it. Removing a connection is explicit. Do not treat blank passwords or mask strings as new saved credentials.
7. Require fresh credentials when changing ntfy server/auth context so an old secret cannot be silently forwarded to a different destination. Auth-mode switches remove incompatible secret material. Validate Postmark host/port/TLS restrictions, username/secret bounds, stream ID, ntfy URL, auth fields and topic syntax. Reject URL credentials, fragments, queries and malformed control characters.
8. Serialize concurrent updates and enforce revisions, including initial-record races. Return a useful conflict rather than overwrite a newer password or public configuration. Keep audit records to actor/owner/provider/action/revision metadata only. Redact external replies and exceptions.
9. Set no-store responses. Exclude secrets from company payloads, workspace search, diagnostics, error reporting and ordinary audit logs. Do not keep decrypted credentials in long-lived caches.

### Frontend

1. Add Settings → Connections for customer and impersonated-customer workspaces. Show separate Postmark and ntfy cards/forms with accessible labels, concise provider guidance and Saved / Not yet verified status.
2. Postmark: fixed transactional SMTP host/port/TLS explanation, SMTP username/access key, password/secret and stream configuration where applicable. The email's From identity remains part of the email; provider sender verification is not inferred from credential storage.
3. ntfy: server URL, auth method, username/password or token, and optional default topic. Explain that notifications go to subscribers of that topic; use an appropriately private/restricted topic for account-specific information.
4. Never prefill a saved secret or a fake mask into an editable secret field. Show Password saved / Token saved separately, with a deliberate replacement control. Blank untouched secret fields preserve the saved value.
5. Field errors stay adjacent to inputs. Save shows pending/success/failure states and prevents duplicate submission. Removal needs a clear named confirmation. Password managers use suitable autocomplete attributes; secrets never enter localStorage, sessionStorage, URLs or frontend analytics.
6. Clear transient secret inputs on successful save, account/impersonation change, cancel and unmount. Ignore stale responses after switching customers. A failed save retains a usable form without exposing server internals. Navigation and direct-route authorization must agree.
7. Stage 1 must not show a working automation-send selector, publish a message, send an email, enqueue work, mutate contact tags/consent or imply that a connection has been verified.

### Stage 1 backend test matrix

Use disposable PostgreSQL/cache, synthetic credentials and no provider network calls.

| Area | Required assertions |
| --- | --- |
| Migration | Intended migration completes; uniqueness and revision constraints work; existing tables/data untouched; upgrade and repeat behavior documented. |
| Ownership | Customer A creates/reads/updates/removes only A; B cannot target A's ID, inject owner CID or use A's connection by provider; unknown IDs do not disclose other accounts. |
| Real session semantics | Valid owned session controls, administrator denial, supported impersonation, role revocation, account moves, cross-provider denial and API-key denial. Fixtures use real Login ownership conventions. |
| Secret storage | DB stores authenticated ciphertext, not password/token; same secret encrypts nondeterministically; round trip works; wrong owner/provider/ID/destination, tampering and malformed envelopes fail closed. |
| Key handling | Missing, invalid, symlinked or overly permissive key files fail safely; no plaintext fallback; correct deployed UID/groups/read-only mounts can read the intended key; unrelated roles cannot. |
| Write contract | Create requires necessary credentials; partial update preserves omitted secrets; replace/remove/auth switch work; blank/mask input behavior explicit; server changes require credential re-entry. |
| Validation | Wrong provider/host/TLS/port, invalid stream/topic, embedded URL credentials, query/fragment, CRLF, Unicode/control boundaries, excessive lengths and unexpected fields rejected. |
| Concurrency | Two initial saves cannot create duplicates; stale revisions cannot overwrite or delete newer data; errors roll back all public/secret changes. |
| Disclosure | GET/list/company/search/diagnostic responses, exceptions and audit/log capture contain no submitted secrets or encrypted envelopes; secret-bearing responses have no-store. |
| No side effects | Save/read/remove never invoke SMTP/HTTP publish, enqueue actions, send mail, edit contacts, alter routes or activate journeys. |
| Recovery | Isolated encrypted-backup restore includes rows and key; restored disposable credential decrypts; cross-owner replay still fails. |

### Stage 1 frontend and browser tests

- Component coverage for fresh/saved Postmark and both ntfy auth forms, validation, omitted-secret updates, replacement, auth/server changes, save/delete confirmation, duplicate-submit prevention and safe error messages.
- Async/session coverage for loading, stale responses, save failures, simultaneous edits, account moves, impersonation entry/exit, role revocation and secret-input cleanup. Assert secrets never enter browser storage or GET-derived values.
- Router/navigation tests for Settings discovery, direct URLs, browser back/forward, cancel and return. Denied admin and foreign-account direct routes must be rejected by the API as well as hidden in navigation.
- Docker browser journey: log in as two synthetic customers; save/readback/reload each provider; verify public settings and encrypted DB state independently; preserve/replace/remove secrets; exercise invalid input and a revision conflict; check console/failed requests.
- Connected Chrome: repeat owner-facing settings journey and administrator/impersonated-customer controls. Use synthetic secrets for screenshots; never capture real populated password/token fields. Review normal typography, spacing, narrow/wide layouts, keyboard focus, error placement and footer access separately from malformed fixtures.

### Stage 1 deployment gate

Complete focused tests, full relevant backend/frontend suites, `vexp.verify_done`, Docker production build and both release-path asset regression checks. Do not weaken assertions. Stage immutable candidate assets into every masking shared mount, preserve fallback hashes, verify exact HTML/manifest, index.css/editor assets and public HTTPS MIME/digests/404s before and after activation.

This stage introduces a migration and private key: use the supported maintenance/schema deployment path if the routine path requires unchanged schema. Do not mark schema unchanged or bypass that gate. Take the authorized encrypted pCloud backup, verify its restore, stage the additive schema/key safely, activate exact images, verify API/worker filesystem access and repeat browser/readback checks. Preserve current database/files/queues on code rollback; no automatic backup restoration or queue replay. Record producer drain/resume and actual availability evidence.

Stage 1 complete means the deployed UI can save customer-owned encrypted credentials and reload safe status. It does not mean live sending is verified. Hand back Chrome and ask the owner to enter their own credentials in EDCOM before live stage 2 acceptance.

## Stage 2 — automation delivery actions

### Postmark email delivery

- Extend existing Send email configuration with Delivery service: EDCOM / Postmark. Default all existing nodes to EDCOM. Resolve the current customer's stable connection at execution; store provider and safe connection/revision metadata, never secrets, in draft/publication/run history.
- Render with the existing bounded email/template pipeline, preserve personalization, link actions, tracking identity and A/B assignment semantics. Confirm whether EDCOM tracking domains meet the intended recovery goal; avoid accidental double link rewriting by Postmark.
- Use certificate-verified STARTTLS and a fixed supported Postmark destination; authenticate with that customer's credentials. Enforce approved From identities and proper message-stream behavior. Do not route this provider through the shared administrative SMTP login.
- Keep current consent/suppression/exit checks. A provider switch must not reclassify a marketing workflow as transactional or revive unsubscribed/bounced contacts. Any distinct essential-service workflow policy requires explicit design and tests, not a hidden bypass.
- Record accepted separately from delivered. Ingest authenticated/correlated provider feedback with customer/run ownership and replay protection. If delivery/bounce callbacks require provider setup, expose clear instructions and keep unavailable metrics honest.
- Connection failure before submission may retry under bounded policy. An uncertain SMTP acceptance must hold for reconciliation; never silently fail over to EDCOM or resend a possibly accepted message. Retries retain subject assignment and durable run identity.
- Disabled/removed/rotated connections, archive/pause and in-flight execution have explicit behavior. A queued action must not drift to another customer's connection or silently change providers.

### ntfy notification action

- Add a Send ntfy notification node using the customer's connection, topic/default, title, body, constrained priority and optional click destination. Use plain-text variable substitution initially; no arbitrary expressions, header injection, attachments, arbitrary headers or action-button execution.
- Explicit UI preview identifies server/topic and that subscriber devices receive a notification. Explain that customer/contact data included in the body goes to that destination. No recipient notification subscription changes are part of the node.
- Bound URL resolution/connect/read/request/response sizes. Validate all resolved IPv4/IPv6 addresses, prevent DNS rebinding by pinning the validated address while verifying TLS hostname, reject private/loopback/link-local/metadata targets and redirects carrying credentials. Keep proxy/environment and URL normalization behavior explicit.
- Authenticate by token or Basic over verified HTTPS; never put secrets in URLs. Restrict published topics, JSON fields and message sizes. Handle 401/403, 429/Retry-After, timeouts and provider failures with sanitized history and bounded retries.
- Durable attempt/claim state prevents duplicate execution from competing workers. ntfy may not offer an exactly-once publish contract: uncertain acceptance is recorded and held rather than blindly retried. Distinguish accepted by ntfy from read on a device.
- Preserve archive/pause/wait/publish-migration and loop/re-entry behavior. Per-contact content is rendered only for that execution, not saved as a shared mutated template.

### Stage 2 backend test matrix

- Legacy EDCOM route behavior unchanged across automation, campaign, transactional and test-send callers; original helper signatures remain compatible.
- Customer/provider selection, missing/disabled/foreign connection IDs, rotation/removal races, unpublished/archived/pause controls, publication fingerprints, dry runs and real execution callers.
- Independent SMTP capture/parser assertions for recipient, From/Reply-To, envelope, subject Unicode/folding/control characters, HTML/text, preheader, tracking links/tags, message-stream headers, absence of duplicate credentials and correct TLS/auth ordering. No secret-bearing protocol logging.
- SMTP failure before AUTH/DATA, definite rejection, accepted response, connection loss after DATA, retry/uncertain hold, two competing workers and recovery from stale claims. Verify durable admissions, subject assignment and history independently.
- Feedback owner/run/message correlation, malicious/replayed/foreign callbacks, duplicate delivery/bounce events and correct counters. No manufactured delivery success from SMTP acceptance alone.
- ntfy isolated HTTP capture of destination/topic/auth/title/body/priority/click URL; template escaping, missing variables, size/control-character limits and safe error history.
- ntfy SSRF fixtures for IPv4/IPv6, mixed DNS answers, rebinding, redirect chains, encoded hosts, embedded credentials, metadata endpoints, proxy inheritance and TLS mismatch. Use owned isolated sentinels; never hostile production probes.
- ntfy 401/403/429/5xx, connect/read timeout, definite versus uncertain acceptance, duplicate execution, pause/archive/connection changes and bounded retry behavior. No secret or contact data in diagnostic exceptions.
- End-to-end disposable journey: absent `logged_in` reaches one Postmark reminder and ntfy action; present tag exits; tag added during wait or just before send suppresses the reminder under existing exit rules. Verify re-entry and historical tag semantics explicitly.
- Regression tests for branch deletion/reconnection, final-node deletion, pending removals, migration decisions, copied workflows, A/B cohorts, tracking/suppression and the existing spacing fix.

### Stage 2 frontend and browser tests

- Provider selector defaults and saved/readback behavior, missing-connection guidance linking to Settings, Postmark sender/stream errors, unchanged email selection/edit controls and connection-safe clone/import behavior.
- ntfy add/edit/duplicate/move/delete forms, topic default/override, priority bounds, preview, variable validation, inaccessible connections, safe transport history and distinct accepted/delivered/uncertain labels.
- Prevent unexpected form-submit/publication, stale dialog saves, double clicks and account-switch races. Confirm old workflows still render/save without new fields and old sessions receive meaningful validation for unsupported new nodes.
- Connected Chrome save/reload/direct URL/history journeys for both node types, field errors, keyboard focus, long content and narrow/wide layout. Inspect console and failed network requests. Use isolated unpublished fixtures for editing/destructive checks.
- Explicit owned live SMTP acceptance: customer enters credentials; identify authorized test mailbox, send one controlled fixture, inspect independent received MIME/authentication, reconcile Postmark identity, durable run/history and expected counters. No real audience or campaign publication.
- Explicit owned ntfy acceptance: identify authorized private test topic/subscriber, send one clearly marked test notification, verify server response/history and device receipt separately. Do not send to a staff/production alert topic without that explicit test destination.

### Stage 2 deployment and completion

Repeat the complete relevant suites, exact-image/runtime checks, verified encrypted backup/restore, asset gates and real Chrome checks. Introduce schema changes only through their supported path. Keep old hashes/fallback images and no queue purges or consent mutations. No new Postmark/ntfy action becomes active merely through software deployment; real workflow publication remains deliberate.

Record exact commit/version, executed tests, local/synthetic/live distinctions, provider/database readbacks, unresolved findings, availability, recovery limits and Chrome handover. If provider credentials or owned test destinations are unavailable, report the precise open live-acceptance gate; do not describe sending as verified from mocks or HTTP 200 alone.

## Primary provider references

- Postmark SMTP transport, credentials and STARTTLS: https://postmarkapp.com/developer/user-guide/send-email-with-smtp
- Stream-specific SMTP credentials: https://postmarkapp.com/support/article/1008-what-are-the-account-and-server-api-tokens
- Transactional versus broadcast streams: https://postmarkapp.com/support/article/how-to-create-and-send-through-message-streams
- ntfy publish API/authentication/topics: https://docs.ntfy.sh/publish/
- ntfy server authentication/access control: https://docs.ntfy.sh/config/

## Scope addition: Unsubscribe contact node

Owner requested this during stage 1. Include it in the stage 1 release, independently of provider sending. The node acts on only the currently enrolled contact in its own customer account, uses existing contact/suppression/counter/consent handling, and ends active marketing journeys. It is terminal in the visual graph. Draft/save/publication do not unsubscribe anyone. Test retained suppression, withdrawal event, counter idempotency, idle and claimed concurrent passes, stale claims, atomic rollback, unrelated-contact/account isolation, graph boundaries, deletion and browser save/reload. Production acceptance uses an unpublished fixture only; real suppression execution is verified in disposable local fixtures.


## Stage 2 implementation and release checkpoint — 10 November

The Send email form now selects EDCOM or the customer's saved Postmark connection; the workflow stores a distinct `send_postmark` type so an older fallback runtime rejects it rather than silently sending through EDCOM. The new Send ntfy notification action supports a frozen default/overridden topic, title, plain-text contact variables, priority and fixed HTTPS click destination. Publishing does not send. The existing `logged_in` exit rule is checked again immediately before submission.

Saved connection login tests are explicit, revision-bound, session-only and rate-limited. They perform STARTTLS/AUTH or an authenticated ntfy account read without publishing messages. Dirty forms disable testing. Credentials remain write-only; DNS-pinned public destinations, verified TLS, bounded deadlines and sanitized errors apply to both tests and real sends.

Provider actions commit a durable reservation before network handoff and a separate outcome before advancing. Definite temporary rejections use bounded backoff; uncertain acceptance holds without automatic resubmission. Competing workers and acknowledgement/transaction failures have isolated regression coverage. Secret-only rotation applies on the next send; changed destinations/authentication context require republication. Native EDCOM callers retain their original route contract.

Postmark MIME retains EDCOM contact links, tags, unsubscribe proof and A/B attribution, while disabling Postmark link/open rewriting. Acceptance counters are explicitly owned by the automation run and cannot update a campaign/message with a colliding ID. Acceptance, delivery and ntfy device receipt remain distinct.

Optional Postmark feedback is configured through Connections → Webhook setup. In the selected Postmark stream, enable Delivery, Bounce and Spam Complaint, keep Include Content off, and use the displayed HTTPS URL plus HTTP Basic username/password. The password stays masked and is discarded on close/account change. Authenticated feedback binds customer, connection, run, recipient, tracking proof, stream and provider message ID, deduplicates callbacks, and applies existing suppression only for hard bounce/complaint. A Postmark Verify example without EDCOM identity is ignored safely. This optional provider-side setup is not assumed complete merely because SMTP works.

The additional spacing audit covers all 129 inventoried SPA routes at 1440px and 390px. Fixes share consistent wrapped button rows and toolbar/modal/pagination spacing while preserving deliberately joined control groups. Targeted controls include segment rules, image pagination, contact list actions, email editor toolbars, connection actions and automation graph/enrolment controls. Closed disclosure contents are excluded from visible geometry measurements.

Release evidence must record final complete backend/frontend results, immutable asset validation and all-route capture review, isolated provider browser save/readback, exact live release/backup restoration receipts, connected Chrome journeys and owned live automation acceptance. Received raw MIME/DKIM and optional live Postmark feedback remain separate evidence gates; diagnostic Inbox receipt alone does not establish them. No real customer journey is published as part of deployment.


## Stage 2 completion

Release `0177a7a99e735363642b767048dd644e46b2b410` is live. The final suite passed 3,024 backend and 757 frontend tests; 129 routes were checked at desktop and mobile widths, with additional menu/dialog and connected Chrome journeys. Actual normal workers accepted one owned Postmark email and one ntfy notification, with durable counter/history reconciliation and the test workflow archived afterward. See [stage 2 acceptance and limits](customer-provider-actions-stage2-acceptance-2026-11-10.md) for encrypted backup/restore, exact assets, preservation and provider-feedback/browser-extension evidence. Optional webhook configuration remains a deliberate customer action in Postmark.
