# Deliverability autonomy acceptance — 8 November 2026

Application: `664193bf0c635217a218398aa76e76b68d0bf9ff`.
Velocity: `sha256:66f39c019d8bbaf8e62fdb5d2f051ba12f8c5620a642ab1afa5d8e885216b2af`.

## Delivered behavior

- Reserved application workers and persistent native traffic classes keep transactional work separate from bulk work. Native recipient connection waits are reported separately for each class; busy or unavailable measurements stay explicitly unknown.
- Automatic due-aware operational checks on the five-minute scheduler identify queued transactional work and sends without a recorded result. Seven-day history is bounded. DMARC inbox checks retain their separate two-hour schedule; local report processing runs every fifteen minutes.
- Recommended actions prioritize the findings. Acknowledging a warning does not resolve it, and later failures or unavailable/stale measurements return to the action list.
- Stronger signing keys are prepared privately on the server. Public additions are in [the DNS instructions](dkim-upgrade-dns-2026-11-08.md). Existing signing remains active until publication and coordinated activation are verified.
- Engagement metadata updates are customer-scoped.
- Customer transactional templates now use a restricted, escaping sandbox with structural, input, collection, iteration and output limits. Both real sending and test sending use the same boundary. Native unsubscribe tokens survive rendering.

The final sandbox fixes a confirmed unsafe general-template execution boundary. A harmless isolated legacy control demonstrated the old execution capability; no production attack or secret-reading probe was used. Arbitrary Jinja programs are intentionally unsupported. Ordinary variables, conditions, bounded single loops, permitted filters and native tokens are tested. The dev API, task and cron services were also updated to Jinja 3.1.6, preserving configuration and volumes.

## Executed tests

| Context | Result |
|---|---|
| Full local backend, current dependency | 2,779 passed; 23 guarded skips |
| Complete baked backend immediately preceding final UI-only change | 2,506 passed; 6 guarded skips; loaded API origin asserted |
| Final immutable baked image focused checks | 1,404 passed; source hashes equal except independently verified generated version |
| Full final frontend | 602 passed in 38 suites |
| Native Go race suite | Passed all packages |
| Recovery-tool regressions after versioned-install capture correction | 17 passed |
| Exact production amd64 sender, isolated SMTP/EDCOM/PG integration | 657 deliveries: 640 bulk, 17 urgent; all reconciled; one suppressed admission |

The exact-binary integration used real SMTP, actual HTTP admission and feedback, persistent queues and a restart. It reconciled 657 sent admissions, 175 applied feedback batches and no unexplained loss or duplicate delivery. Transactional p50/p95 were 0.435/0.619 seconds in that fixture; this is not a production latency guarantee. Bulk kept progressing. Persistent wait measurements were independently checked before/after restart and drain. Public egress was disabled for heavy tests.

The vulnerability scan reported one unknown-severity Go advisory, GO-2026-5932. Its affected OpenPGP packages are absent from the actual 216-package build graph. The finding is retained with applicability evidence rather than hidden. [Official Go advisory](https://pkg.go.dev/vuln/GO-2026-5932). The template boundary follows [Jinja sandbox guidance](https://jinja.palletsprojects.com/en/stable/sandbox/) and the [current security change log](https://jinja.palletsprojects.com/en/stable/changes/).

## Real accounts and delivered links

Only the three authorized burner accounts were used. Two intended messages reached Phil; both had exact Unicode subjects, expected escaped body content, correct recipient and native sending IP, verified aligned DKIM signatures and signed one-click unsubscribe headers.

The actual received MIME supplied the links tested over public HTTPS:

- Tracking redirected to the exact intended Beacon URL.
- GET and HEAD displayed confirmation without withdrawing consent.
- Empty POST and tampered-token POST did not unsubscribe.
- The first message's visible confirmation form was submitted twice successfully.
- The second message's signed one-click header was submitted three times successfully.
- Independent database readback confirmed suppression after each withdrawal.
- Replaying an old consent operation could not re-enable the address.
- Fresh explicit consent restored eligibility for the second message without waking old automation passes.
- A request submitted while unsubscribed ended as Suppressed before SMTP.
- Read-only INBOX and junk-folder reconciliation across all three burners found exactly the two intended messages, no blocked-message delivery and no extra delivery to Dave or Monty.
- All six original suppression states across the owned test company and Beacon were restored. The test company's original empty route permissions were restored.

A tampered-token request receives a fail-closed 503 when native durable feedback is held rather than applied. The exact refusal body and absence of an applied acknowledgement were checked; persisted consent remained unchanged. Three deliberate invalid-token batches remain held for audit, not replayed. One connection timed out during scanner checks; fresh public GET/HEAD connected successfully and the corrected complete journey passed. This is not a claim of zero transient network failures.

The first invalid test template failed before SMTP and led to the sandbox repair. It never arrived. A mailbox helper initially misquoted a junk-folder name; its corrected read-only reconciliation passed.

## Browser acceptance

Actual Chrome journeys covered administrator monitoring, persisted warning acknowledgement, escalation back into recommended actions, Show finding navigation, unavailable/unknown age states and signing-plan publication/drift. Independently seeded expected counts were matched, not merely presence of rows. Ordinary customer login showed the twelve expected public-corpus reports and exact message counts; direct admin access was refused.

The final deployed administrator monitor and Beacon customer reporting pages rendered after hard refresh. Beacon still shows one genuine Google report: three messages, all passing identity checks, independently recorded through IMAP. The old inbox remains connected during managed-route overlap. These checks did not use synthetic reports to complete Beacon's handover.

Final fixture browser diagnostics recorded zero failing/non-200/non-304 requests out of 54 and zero console errors after clearing extension-only messages. Final live native DevTools opening was unavailable through the current control surface; public deployed JS/CSS hashes, MIME types and missing-script 404 were checked independently. Do not describe HTTP clicks from received email as Chrome email-client clicks.

## Deployment, recovery and operations

Consumer-first, hardened worker and backup guards were retained. An attempt to release an older intermediate commit was refused by the current-main guard; the final tested commit was deployed directly. No guard bypass, queue purge or automatic rollback was used.

Pre-activation encrypted snapshot:
`7e33476f8aad2aa42bea62358f13d4ff124eddb6740dbea9a649e8393b499038`.

The original previous native sender has a full stopped checkpoint, independently restored from encrypted snapshot:
`eb83dcdaff0a1b1df8225573b055107d4991ce5649f1adc271fd4f222a5a62de`.

The current sender also has an online static recovery checkpoint, independently restored from encrypted snapshot:
`e87ebdc7b5b27ffcbbd7c2d7ce2a6af2b057cb8f0a87ca4645688bf773aa1302`.
It is explicitly not a full stopped queue checkpoint and cannot be automatically restored. Its first capture attempt correctly exposed an assumption about legacy compose files; the helper now validates a versioned release journal against the actual installation and image, with negative regression tests.

The immediate previous application fallback predates the template sandbox; it is retained for controlled recovery, not an automatic safe rollback. All original Velocity fallback installations and version journals required by certificate renewal are preserved. Certificate deploy-only verification passed against the current sender without restarting it.

Final data/source restore and post-cleanup receipts are recorded below when complete.

## Remaining external gates

- Publish the two additive DKIM TXT records manually, then verify and coordinate signing activation and actual received-message authentication. Do not remove old records.
- Wait for a genuine matching report through Beacon's managed address before completing mailbox handover. Keep the working IMAP credential/cursor during overlap.
- Provider complaint-loop/reputation enrollments require eligible provider accounts. Microsoft mailbox/client acceptance remains unavailable after the account signup block.
- Spamhaus integration remains deferred.
- Optional AI explanation requires an explicitly configured service and privacy/cost decision; deterministic monitoring and recommendations work without it.
- Long-term reputation, inbox placement and week-long soak evidence require elapsed real traffic. They cannot be replaced with synthetic tests.

No provider complaint was fabricated, no delisting request was sent, no customer bulk campaign was launched, and no production queue was replayed. This report closes the executed slice; it does not mark every historical catalogue variant complete.

## Final recovery and cleanup result

The post-cleanup actual nightly backup succeeded and was independently restored again:
`db6cbe48fd64f9bd29bac36f0ccbbdf95685a93e7f6a6a95e16315a1b56610cb`.
All 185 PostgreSQL table counts matched. Selected cloud file hashes, spool integrity, route configuration, paused owned profile, staged signing plan and customer-bound mailbox decryption passed. The earlier same-release snapshot `770fa6278192d3c98b3084e3829aaeab166c95be0f3da1ae224dffdecbd554d4` passed the same independent restore before cleanup.

Portable toolkit/source snapshot `c94f0bc2e50c05085bc4141d19006168ec9be6ce2177ab153bcd0be2ac1fd575` independently restored the source archive, tested operator fix and regressions, runtime/callback bootstraps, AGENTS instructions and public DNS instructions. Production credentials/private signing keys were not copied into the source kit; application configuration is protected separately in the encrypted data backup.

Four obsolete, unmounted checkout directories and one obsolete archive/metadata cache pair were removed after current restore verification. Active 664193bf and immediate previous d4f15a0 remain. Two completed, regenerable source fixtures were also removed after the first cleanup left only 149.94 GiB; final EDCOM free space is **150.39 GiB**. The subsequent real backup and isolated restore both passed, and temporary restore storage was removed. No customer volumes or logs were deleted. Original old-server fallbacks and certificate-renewal journal chains remain intact; the old sender host has 8.26 GiB free after removal of this phase's unused scanner cache.

The actual reserved worker pair was observed with separate queues, concurrency one per consumer, dropped capabilities and no-new-privileges. Real cron-spawned processes had supplementary group 1001 required by the reporting spool. The ordinary scheduled run completed at 15:20:40 UTC; its zero queued/zero unrecorded transactional result counts matched a fresh independent calculation with complete identity evidence. All active services had zero restarts and no OOM. The final ordinary post-cleanup monitor result is appended below.

The four disposable local browser fixture containers and their two networks were removed. Only the original three user browser tabs remain open; saved groups were left intact. Normal development services remain running with Jinja 3.1.6.

Additional manual configuration findings remain visible: incoming SMTP encryption for mta.happymongoose.co.uk and the signing-domain inventory require coordinated certificate/domain review. They are not turned into healthy results merely because the application and native queues pass. No unapproved DNS, domain coverage or certificate-identity assumption was introduced.

Private evidence: `/root/edcom-git/diagnostics/managed-dmarc-664193bf0c63/`, `/root/velocity-release-tools/autonomy-d4f15a05d373/` and `.build/autonomy-*`. The workspace's vexp index still points to the separate members repository; its empty verify_done result is not EDCOM verification. The actual EDCOM tests and immutable deployment checks above are the evidence.

The monitor uses five-minute scheduler ticks and completion-based due times; checks can therefore land on the following tick rather than exactly five minutes later. This affects alert latency, not queue ownership or transactional delivery. No exact five-minute alert guarantee is claimed.

Final normal scheduled run completed at **15:30:39 UTC** with host health **pass**, **150.39 GiB** available, transactional delay checks **pass**, no stale scheduler and no pending run. A menu-driven hard refresh of the live admin page displayed the same completion time and EDCOM host **Looks Good**. The transient low-space incident cleared through fresh measurement, not acknowledgement.
