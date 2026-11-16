# Fixed-address automation email notifications — 16 November 2026

## Behaviour

“Notify by email” is a separate, movable, fall-through workflow node available without an automation email asset. It sends a plain-text message to one fixed recipient, with fixed sender/name/optional Reply-To, subject and message. Contact fields in the subject/message describe the enrolled contact; the recipient is never derived from that contact. Delivery choices are Velocity through the assigned EDCOM postal route, or the customer's saved Postmark connection. Blank Reply-To uses the sender address.

The notification has no Cc/Bcc, contact tracking links, unsubscribe headers, reply capture or contact-list insertion. Velocity uses the existing single-address transport with an explicitly safe header template, independent of marketing headers, and rejects fallback to other bulk providers or demo-mode no-op delivery. Postmark uses an independently composed MIME message with open/link tracking disabled. Native sender acceptance and Postmark SMTP acceptance are not mailbox delivery confirmation. These operational notifications do not contribute contact engagement samples.

The existing bounded provider reservation, connection fingerprint and execution claim protect each handoff. Contact exit rules, account/workflow pause, sender verification and connection ownership remain enforced. Uncertain outcomes are held rather than blindly repeated; an accepted message followed by a failed acknowledgement is not resent. New node types fail closed on older runtimes. No migration is introduced. Journey history shows the actual fixed recipient and subject separately from the enrolled contact.

## Local acceptance

- 302 isolated backend checks passed across notifications, existing providers, journey inspection and automation execution. A further 51 transport/debug/reserve checks passed after the single-address header safeguards, and 41 focused provider/notification/journey checks passed after adding recipient history. Counts overlap and must not be added together.
- 105 focused frontend checks passed across six suites, covering node discovery without email assets, graph editing, provider switches without changing notification type, fixed recipient validation, Save/Cancel, plain-text fields, hidden-state omission and recipient history. Existing notification/structure/journey controls remain covered.
- Actual HTTP execution tests independently parsed Postmark MIME and inspected the real native request. To/envelope recipient are only the fixed team address; Cc/Bcc and contact recipient lists are absent. Subject/body personalisation refers to the contact, while contact/list/engagement records remain unchanged. Native headers omit marketing unsubscribe and extra recipient fields. Both transports hold ambiguous sends and avoid duplicates after acknowledgement failure.
- Chrome used the existing signed-in administrator and an owned disabled, log-only fixture with no enrolments. Edited the graph dialog, rejected a contact variable as recipient, verified missing Postmark connection blocks saving, selected Velocity, saved and hard-reloaded. Independent database readback matched notification type, fixed address, Unicode subject and provider. The alphabetic Add Node menu exposes “Notify by email”. Desktop and iPhone SE 375 × 667 layouts were inspected; lower help/provider/Save/Cancel controls remain reachable. The development SockJS unload-policy warning is separate from production acceptance.
- All three existing burner mailboxes passed authenticated read-only IMAP and SMTP connection checks. No real customer workflow, consent or sending configuration was changed for local acceptance.
- vexp remains indexed to Beacon, not EDCOM. Actual EDCOM source, Docker checks and browser evidence are authoritative.

## Release and live acceptance

Pending at candidate creation: full server build/runtime gates, required encrypted pre-update pCloud backup and independent restore, exact public assets before/after activation, actual trigger-to-burner delivery through both providers, confirmation that the contact mailbox gets no copy, final live Chrome checks and fixture cleanup. Release supports new database writes when users configure/execute notifications, so use the required backup deployment path.
