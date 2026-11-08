# Inbound SMTP encryption and certificate renewal

The SMTP TLS candidate is staged; live activation and public acceptance are still pending. It adds STARTTLS to Velocity's existing SMTP listener when a valid private certificate bundle is installed. It does not add SMTP AUTH, force inbound TLS, change recipient/relay rules, or change outbound delivery TLS policy.

## Certificate handling

Velocity reads `/conf/smtp-certificate.pem`, containing the full certificate chain and matching private key, with mode 0600. The listener hostname must be covered. Missing or invalid initial configuration leaves the existing SMTP service available with a visible STARTTLS warning; this is not a successful TLS configuration.

The listener permits TLS 1.2 and 1.3. Its certificate callback rechecks validity and hostname and reloads an atomically replaced bundle on the next handshake. Invalid replacements fail the handshake instead of silently retaining an old certificate. Symlinks, FIFOs, insecure permissions, mismatched keys and bundles over one MiB are rejected. Renewal does not restart the sender or replay mail.

`dev/host_smtp_certificate_renewal.py` is the root-side helper. A private configuration has this shape:

    {"version":1,"domains":["mta.example.com","mta-alias.example.com"],"address":"192.0.2.1"}

The first hostname identifies an existing Certbot lineage. Initial issuance is a separately reviewed operation using the existing ACME account; the helper only renews an existing lineage. Configuration must be a private root-owned regular file. Do not commit the operational configuration, certificates or private keys.

The helper validates the active native container, exact bind mounts, image and versioned recovery chain. It serializes with deployment and certificate locks, checks chain/hostname/key, writes one atomic private bundle, and probes each configured hostname through actual public SMTP using strict certificate validation and the expected certificate fingerprint. Failed readback restores the preceding bundle. It never restarts the sender.

Use `--dry-run` to exercise actual ACME renewal and assert serving files remain unchanged. `--deploy-only --stage-only` prepares a bundle before a guarded sender cutover and explicitly records activation pending. Stage-only is not public acceptance. Normal due-only renewal must run under an installed monitored host timer after live acceptance; preserve the separate tracking certificate timer and its original configuration.

## Release gates

- Run the native test suite, exact-binary SMTP handshake/renewal fixture and exact-binary coupled priority/restart/suppression rehearsal without public egress.
- Retain vulnerability scan findings and inspect affected package reachability.
- Pause the exact installed producer topology, gate new management sends, drain SMTP and management sessions, then capture a complete stopped native checkpoint.
- Independently restore the encrypted off-host checkpoint before activating a separate versioned installation. Preserve original installations, images and certificate parent directories.
- Verify actual public STARTTLS for all configured SMTP names, the exact certificate and modern TLS versions. Restore original ingress/gateway configuration and resume the verified producer queues.
- Run the real renewal dry-run and normal due-only invocation, confirm no sender restart, and wait for ordinary health monitoring to observe the new capability.

The staged AMD64 candidate is `sha256:7b2e9465cf36dc48988189f6149e217fe5d4003cac32fc2c6f4a814f9ff43262`; binary SHA-256 `a15d04dd023b939ddaca6f76bde18d33679178afd08ba743cd348cb5409b1b5c`. Its isolated rehearsal reconciled 657 actual SMTP deliveries, zero losses/duplicates, and preserved transactional priority under bulk contention.

The scanner reported GO-2026-5932 for the module containing OpenPGP. The [official advisory](https://vuln.go.dev/ID/GO-2026-5932.json) concerns the unmaintained OpenPGP package. Keep the scan and actual dependency-graph evidence together; do not describe an unexamined or unreachable module-level finding as fixed or claim there are no advisories.
