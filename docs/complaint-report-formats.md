# Complaint report formats and acceptance boundaries

Research checked 17 November 2026. Public examples describe structure, not proof
that a report came from a provider. All test addresses and identities must be
owned disposable fixtures. Never put received reports or real unsubscribe URLs
in this repository.

| Source | Published behaviour | Coverage to exercise |
| --- | --- | --- |
| [Microsoft JMRP](https://substrate.office.com/ip-domain-management-snds/postmaster/services) | Reports return selected original message headers. | Header-only original, recipient removed, opaque send/contact identity retained. An actual authenticated JMRP sample is still required to establish which headers Microsoft preserves. |
| [Yahoo/AOL CFL](https://senders.yahooinc.com/faqs/) | ARF reports contain original headers and machine-readable metadata. Yahoo also operates the AOL feedback loop. | ARF with metadata, header-only original, optional recipient, additional metadata fields. |
| [Gmail FBL](https://support.google.com/mail/answer/6254652?hl=en) | Aggregate campaign identifiers and complaint data appear in Postmaster Tools. | Separate aggregate monitoring; do not invent individual Gmail complaint emails or suppress a guessed recipient. |
| [RFC 5965](https://www.rfc-editor.org/rfc/rfc5965) | Standard multipart/report structure with human-readable text, message/feedback-report and an original message or its headers. | Full original and header-only original, folded headers, encodings, malformed/ambiguous MIME, missing identity and replay. |

The Go corpus tests use synthetic RFC-style reports, **not captured provider
messages**. Parser tests inject verification only inside the test process.
Production provenance still requires the configured provider signing domain and
a valid signature covering the report. Matching a From address is insufficient.

An owned burner report may prove SMTP ingestion, quarantine and (with an explicit
fixture-bound operator approval) downstream handling. It cannot prove genuine
Microsoft provenance or compatibility. Keep that acceptance gate open until an
authenticated provider report has been inspected privately.

In particular, the current parser requires the original List-Unsubscribe header
to recover send/contact identity. If a provider omits it, retain and alert on the
report; never infer identity from the subject or silently discard it.
