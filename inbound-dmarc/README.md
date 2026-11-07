# Managed DMARC reception

EDCOM can allocate an opaque reporting address for each customer-verified domain.
Existing customer IMAP connections remain supported. A customer must explicitly
confirm replacement of an IMAP connection; saved reports remain available.

The receiving service is separate from Velocity and the application networks.
Postfix handles public SMTP, relay restrictions and STARTTLS. Its private
before-queue SMTP handler acknowledges a message only after bounded persistence.
Storage failure or quota exhaustion returns a temporary SMTP failure; the
sending server retains responsibility. There is no customer IMAP account or
outbound relay in this service.

## Persistence and ownership

The dedicated state directory is mounted at /state in the receiver and
/managed-dmarc in the application cron container. Do not mount it in a public
file bucket. Only verified, enabled domains of enabled managed profiles enter
the recipient map. Collection resolves ownership again from PostgreSQL.
Message To/Delivered-To headers never select a customer. The XML policy domain
must match the addressed domain as well as current verified ownership.

The SQLite spool uses a cross-process lock and rollback journaling. The initial
WAL design failed a real concurrent Docker Desktop acceptance test and was
replaced. Admission is limited to 12 MiB per message, 256 MiB/1,000 stored
messages globally, and 48 MiB/100 messages per address. A separate physical page
limit also bounds the SQLite file. Quarantined mail counts against these limits
and expires after seven days. Pending mail is not automatically deleted.
The collector processes addresses fairly and imports reports idempotently.
Processing receipts are capped at 100,000 per customer. At capacity, new
imports defer to operator archiving; saved history is never silently deleted.

The receiver uses UID/GID 1001. Its private state directory is mode 2770
and database/lock files are mode 0660. Database files are precreated with
explicit permissions; a restrictive process umask must not remove group writes.
Rollback journals retain group access so either UID can recover an interrupted
writer. Hardlinked or non-regular database files are rejected. The hardened scheduler retains its
existing user and dropped capabilities and needs supplementary group 1001.
Do not solve access failures by granting DAC override or world permissions.

The state directory must support reliable POSIX file locking. Native Linux
storage is preferred for service fixtures. Dovecot's separate acceptance fixture
uses a Linux Docker volume because Docker Desktop host bind mounts broke its
dotlocks. No production SSRF or TLS verification exception is introduced.

## Operator activation gates

1. Build an immutable image from the reviewed source and hash-pinned dependency
   manifest. Preserve the previous application and sender fallbacks.
2. Use a dedicated reporting hostname with A/MX records and external-report
   authorisation. Obtain a valid certificate and configure renewal/reload.
3. Prepare the private state directory (UID/GID 1001, mode 2770), cron-only
   mount, intended migration and private configuration. The Postfix queue-root
   bind at /var/spool/postfix must retain the image default mode 0755 so its
   unprivileged processes can traverse it; message subdirectories remain private.
   Live deployment caught a 0700 bind-root error that anonymous-volume fixtures
   did not reproduce.
 The config file is
   /config/dmarc-managed.json, mode 0600:
   `{"format":1,"reporting_domain":"reports.example.org","ready":false}`.
4. Run SMTP/TLS, recipient/relay, quota/read-only, concurrency, crash recovery,
   backup/restore and admin/customer browser acceptance before setting ready.
   Keep existing customer report destinations until the replacement is proven.
5. Publish TCP 25 on the chosen reporting IP only. Do not expose the private
   SMTP handler, socketmap, Docker socket, authentication or submission ports.
6. Use the tested capability set, 512 MiB memory limit, process limit and
   isolated Docker network. The image health probe verifies SMTP STARTTLS,
   certificate expiry, private reception and spool writes as UID 1001.
7. Preserve the immutable image ID and deployment/unit/configuration receipts.
   Complete backups include the separately isolated receiver image and mounts.

The cron entry calls api.dmarc_managed.tick once a minute. IMAP profiles retain
their existing five-minute scheduling entry and per-profile cadence. The host
agent reports signed resource measurements independently of application jobs;
it grants the backend no SSH or Docker command access.

## Recovery

Online and maintenance backup code holds the spool lock from the PostgreSQL
dump through file capture. SMTP admission may temporarily defer during that
window. This avoids a report being absent from both the database snapshot and
the pending spool. It does not make unrelated application/Redis snapshots
atomic, and does not authorise automatic database restoration or queue replay.

Restore the matching database, private mailbox key/configuration, managed spool,
certificate material and immutable receiver image using the operator recovery
procedure. Recheck customer ownership and settings before resuming collection.
Spool replay is safe through report deduplication. Never silently discard
pending mail, replay unrelated sending queues or restore Redis automatically.

## Executed acceptance tooling

- dev/rehearse_dmarc_spool_permissions.py: actual dropped-capability root denial,
  group-only shared-spool access and receiver UID access on a native Linux volume.
- dev/rehearse_managed_dmarc_receiver.py: real SMTP/TLS, unknown recipient and
  relay rejection, envelope routing, abrupt restart, mixed-runtime concurrent
  collection, quota/read-only backpressure, size/recipient limits and no
  unexpected retry queue.
- dev/rehearse_dmarc_imap_corpus.py: 383 actual TLS/IMAP messages through Dovecot,
  frozen independent report expectations, ownership scope and unchanged flags.
- dev/rehearse_dmarc_uid_reset.py: actual Dovecot UIDVALIDITY change and safe replay.
- test/fixtures/dmarc_public: licensed, pinned public upstream fixtures plus
  separately labelled generated packaging. These are not hundreds of verified
  original provider messages.
- dev/release_tools/tests/test_managed_spool_backup.py: snapshot ordering,
  failure release and receiver recovery identity boundaries.

The browser and IMAP fixtures are synthetic-only and internally networked.
Their DNS resolver override must never be shipped to production. Passing a
fixture does not by itself establish live deployment or provider report arrival.

Host agents run with ProtectSystem=strict and ProtectHome=true. Disk space is
sampled without writing. Read-only status comes from /proc/1/mountinfo so the
service sandbox is not misreported as a read-only host disk. Unavailable or
malformed host mount evidence fails the observation instead of inventing status.


## Scheduler identity acceptance

BusyBox cron calls initgroups for each root job. Docker group_add alone does not preserve the private spool group in those children. In the migrated production runtime, mount a reviewed copy of the image's group database read-only at /etc/group in the cron container only. Preserve every original entry and add root to GID1001; reject a conflicting GID or group name. Keep the root filesystem read-only and retain the existing SETUID/SETGID capabilities, with all others dropped. Do not grant DAC override, make the spool world-accessible or alter host group membership.

Verify an actual cron-spawned child under those exact restrictions can perform a SQLite write and rollback against a native Linux volume. After deployment, verify the normal scheduled collector exports the alias and updates its persisted heartbeat before advertising readiness or sending acceptance mail. A successful docker exec test alone is insufficient. Preserve the group file, receiver configuration, private key and spool together in encrypted recovery backups.

The public Postfix listener disables DSN advertisement and SMTPUTF8 because its private aiosmtpd sink does not implement those extensions. This follows Postfix's before-queue filter compatibility requirement: https://www.postfix.org/SMTPD_PROXY_README.html . Test EHLO both before and after STARTTLS, DSN-aware sender fallback, and rejection of unadvertised MAIL/RCPT parameters. This receive-only service does not promise delivery-status notification generation.
