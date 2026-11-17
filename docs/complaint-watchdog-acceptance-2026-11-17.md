# Complaint watchdog acceptance — 17 November 2026

Operational deployment only: the application remains at
`52690b4ca79c7762a7f31a6c75940f544d28bc0a`; Native remains on its existing sender
image. The watchdog runs independently of application workers. Only EDCOM has
the Postmark credential and enabled timer. Native has a pinned, source-restricted
SSH forced probe, with no outgoing monitor key or enabled monitor timer.

## Automated and real-runtime evidence

- Ten Docker watchdog regressions passed: notification confirmation/deduplication,
  daily reminders, recovery, four-per-day cap, failed submission retry, private
  atomic files, symlink rejection, pinned/fresh peer identity, direct read-only
  DB queries, YAML trust configuration, S775, overdue feedback, held complaint
  records/batches and unreadable held feedback.
- The complete Native `go test ./sender` package passed, including the new
  standards-based complaint-format cases and existing cryptographic/durable
  feedback tests.
- Fifty backend tests passed against disposable Docker DB/cache instances:
  native receipts, negative-feedback suppression, admission and transactional log.
- A systemd-spawned acceptance process used the real monitor protections, private
  isolated state and real SSH. An invalid host-key file was detected; restoring
  the configured peer recovered the probe. The restricted key ignored an
  arbitrary harmless command and returned only its fixed probe. Test notices
  were captured locally, so this fault exercise sent no extra emails.
- The installed systemd timer completed an ordinary run, persisted the genuine
  S775 backoff and missing-provider-trust conditions, and received SMTP acceptance
  for its alert. Inbox placement was not independently read back.

## Real complaint email evidence

Two messages were sent through the authorised burner's authenticated SMTP service
to the real complaint address. One contained headers only with the recipient
redacted; one contained the full original owned message. Both actually reached
Native and were retained unverified. An independent Python MIME parser and
dkimpy verified the received outer reports and burner DKIM signatures.

An isolated one-shot operator tool used the real Go parser, exact received hashes
and exact expected events. The application independently verified the signed
recipient token, isolated test-account ownership, and the original injection and
delivery records before either event was admitted to the real durable outbox.
No provider trust setting was relaxed. Both durable events became `applied`.

The logical complaint log, transactional complaint statistics and hourly complaint
statistics each increased by exactly one across the two report representations.
The owned contact's complaint flag was set; its prior unsubscribe remained. Other
owned contacts were unchanged. No account was reconsented and no customer message
was resent. The two resolved reports and their original unverified metadata were
moved into a private review archive with a separate fixture disposition receipt.
Unrelated held data was untouched.

## Actual Chrome journeys

Hard refresh and direct navigation showed the isolated customer account. The
existing single message row changed to **Complained**. Its popup showed
**Complained: Yes**, retained original transport history and inferred-open text
for the existing click. Escape returned focus to the same row. A normal screenshot
confirmed rendering and accessible pagination.

People navigation showed exactly the three owned contacts: the tested contact
displayed **Complaint recorded**, while the other two retained their restrictions.
Contact details displayed the complaint and previous unsubscribe; Back restored
the People list. No contact form was saved during browser checks.

DevTools captured 52 requests on the contact journey, with none remaining after
filtering out HTTP 200/304 responses. The console showed extension runtime
connection errors, not an application error. DevTools was closed afterwards.
Public HTTPS verification also matched all 25 runtime assets to the exact current
candidate and confirmed missing static files return 404. No frontend release was
activated as part of this operational change.

## Recovery and remaining coverage

Root-private recovery packages include source, configuration, permissions, units
and the exact restricted access material. Each package is independently extracted
and every file digest/mode checked. Copies are included in the existing protected
configuration backup mount; encrypted pCloud backup and restore receipts are
retained privately with the operating evidence. Raw reports, signed URLs and
credentials are not part of this Git record.

Genuine Microsoft report acceptance remains open. The burner fixtures establish
transport and owned processing, not Microsoft's signing identity or precise
retained-header contract. Unknown provider reports remain held and alertable.
Gmail's aggregate feedback is a separate reporting mechanism. EDCOM host outage
cannot email through this EDCOM-only credential arrangement.

The requested 150 GiB data reserve was already unmet before this task. Recovery
assets and production data were preserved; no broad cleanup was used to hide it.
