# DMARC corpus and monitoring expansion — 8 November 2026

Status: deployed and accepted with the scoped evidence below. Application release: dd6b28994863dd8d440959eba192c590f05fee4f. Genuine managed-route arrival and the explicitly listed external gates remain open.

## What changed

The public test corpus now has 320 distinct unchanged XML files: the original 20 plus 300 new files from [DmarcRua](https://github.com/danielsen/DmarcRua), pinned to fd60bebf228b25d1e03aba30fad0d3b826deeee9. MIT licence and exact hashes are retained. These are public, sometimes anonymised fixtures, not 320 authenticated original provider emails. The selection covers 74 distinct reporter values, 91 combinations of schema/policy/IP/size characteristics and 1,598 rows. Upstream sample count alone is not a quality measure: 3,174 distinct positive candidates and 44 known-invalid candidates were inspected before selection.

Independent frozen expectations cover domain, report identity, times, rows and alignment totals. 296 additions are valid; four are deliberately rejected. Three have invalid aggregate SPF alignment result "none"; one has a malformed namespace URI. Production validation was retained. Generated MIME, archive, Unicode, ordering and duplicate variants are labelled as generated, rather than counted as additional real reports. Frozen expectations rebuild byte-for-byte identically.

The operator dashboard adds recorded delivery-event trends for two complete 24-hour windows, including temporary/permanent failures and deferrals, and identifies known blocklist hostnames in recorded SMTP errors. Counters describe events, not unique recipients or Inbox placement. Transactional statistics do not retain the sending IP; the screen says so. Collection is read-only, scoped, bounded, time-limited and separate from other health checks. Raw diagnostics and recipient addresses are not returned by this aggregation.

Manual Spamhaus links use its official checker. Opening a link does not update EDCOM status. No website scraping, submissions key or unlicensed DQS access was introduced. Opt-in hourly SpamCop checks validate known listed/unlisted controls first; access errors and unexpected results are unavailable, never a clean result. [SpamCop DNS documentation](https://www.spamcop.net/fom-serve/cache/291.html), [Spamhaus DNS usage](https://www.spamhaus.org/faqs/dnsbl-usage/).

An internal adapter edge case could reuse the reserved monitor-execution key, fail persistence and leave a run active until timeout. Reserved keys are now rejected with a retained failed-run record and cleared active state. A regression covers the actual database behaviour. No public authentication boundary was bypassed.

## Executed automated checks

- Full backend: **2,711 passed, 23 guarded skips**. The separate 41 guarded checks passed in the preceding phase; they were not repeated for unchanged recovery code.
- Full frontend: **593 passed across 37 suites**.
- Exact server-built application image, without source overlays: **1,303 passed**, all source hashes verified.
- Candidate rehearsal under actual production worker user, capabilities, read-only root, memory/PID limits and reserved queue topology: passed on isolated PostgreSQL/Redis.
- Expanded database replay: 296 unique imports, 296 duplicate replays after UID reset, four expected rejections; every imported report was checked against frozen facts, with owner access and cross-owner denial.
- Actual certificate-verified TLS IMAP: 307 generated MIME messages through Dovecot and the collector; 12 imports, 288 duplicates, one outside-scope and six unrecognised. All 307 messages remained present and unseen. This is real IMAP transport in a disposable fixture, not public MX or provider-origin proof.
- Candidate query against live statistics in a read-only repeatable transaction: 0.0154 seconds, complete, three aggregate rows, 17 current/14 previous successful events at the recorded 11:00 UTC window boundary. No blocklist references in those windows.
- Live SpamCop DNS known-positive and known-negative controls passed; owned outbound IP returned no listing at that observation.

Failed test-driver attempts remain recorded: the initial independent oracle needed explicit schema-invalid rejection classifications; database fixture teardown used the wrong delete filter; fixture startup checked the temporary PostgreSQL socket before TCP readiness; an attempted second tenant correctly hit domain ownership uniqueness. Drivers were fixed without relaxing production ownership or parser rules. The monitor reserved-key failure above was fixed in production code. Retained failed/abandoned fixture runs were not erased to make history green.

## Real Chrome acceptance

The disposable environment blocks API egress and uses only synthetic accounts and public fixtures. Real login, Customers navigation, monitoring filters, hard refresh, manual-link targets, Run checks now, history and View run were exercised. All five manual targets and the exact broadcast/transactional current/previous counters were checked against independently seeded facts. The Run checks runner was operator-assisted in this local fixture; it is not unattended scheduler evidence.

Login as Customer opened the specifically identified owned account. Twelve IMAP-imported reports and their totals matched frozen expectations. The Yahoo-labelled fixture showed 263 messages, 260 aligned and 17 source rows; source-detail results matched independently. Direct customer access to operator monitoring was denied. Separate real HTTP controls verified admin 200, impersonated monitoring 403, own reports 200 and cross-owner report 404. The test impersonation tab was closed.

Chrome's actual Console was empty after hard refresh. Network details showed the changed deliverability endpoint returning 200 OK and its expected JSON. DOM/log automation APIs are unavailable in this connection, so native Chrome and DevTools were used. This is not an exhaustive browser network export; external font traffic in the isolated environment is not a production-delivery test.

## Remaining external evidence

Beacon's additive DNS edit was previously verified. At 10:50 UTC, both collectors were connected but no genuine Beacon report had arrived. Keep its original encrypted IMAP credentials, cursor and two-hour interval throughout overlap. A synthetic message is not sufficient evidence to finish its handover.

Microsoft mailbox testing remains pending: the owner's Outlook signup was blocked. No bypass or new account creation was attempted. Spamhaus licensed automation, provider enrolments, coordinated 2048-bit DKIM rotation/manual DNS and Inbox-placement evidence remain separate gates. These checks do not guarantee inbox delivery.

## Final live deployment, recovery and capacity

These gates passed as recorded below. Historical observations above are superseded where the final readbacks differ.

## Final live acceptance

Application **dd6b28994863dd8d440959eba192c590f05fee4f** is live. Native Velocity was unchanged in this phase. Guarded activation used encrypted pre-update snapshot **846dae854bda27892fe251cf42aa571bd2ae6cba67a2c15226ffe1b843c24d72**, independently restored before activation. Current plus immediate fallback 21a4cc1 remain available.

The ordinary scheduled run at **11:40:38–11:40:40 UTC** completed 33 observations using the new application and configuration revision. SpamCop's positive/negative controls passed and the owned sending IP was not listed. Trends were complete and matched the independent query: broadcast burner-domain 13 current/9 previous successful events and one current deferral; Gmail two current/zero previous; transactional burner-domain two current/five previous, with IP correctly marked not recorded. No matching blocklist references were recorded. No Spamhaus clean-status claim is made.

The real administrator's Run checks now request at 11:42:22 was picked up by ordinary cron at **11:45:38**, completed at **11:45:40**, and appeared as completed with 33 checks in Chrome. View run opened the persisted trends. Server health for EDCOM and Velocity, suppression consistency and execution health passed. Actual workers remain exactly one bulk/interactive consumer and one transactional consumer, one slot each.

Live Chrome hard refresh loaded the new JS/CSS and six expected official Spamhaus links. Exact live trend counts matched authoritative statistics. The fresh Console was empty; Network showed **zero requests outside 200/304 among 45 recorded requests**. Older LastPass extension messages were identified as extension-origin, not application errors. Browser DOM/log APIs remain unavailable. A transient customer request warning cleared on a second hard refresh; persisted data and report sources loaded normally.

A genuine Google report arrived in Beacon's original IMAP inbox at 11:10:43. Independently fetched with certificate-verified TLS and unchanged flags, its Google-domain DKIM signature verified against public DNS in the existing test image. Its attachment exactly matched the stored report: three reported messages, all aligned. Chrome's customer report and source views matched all three independently checked rows: 50.31.156.126, 52.128.40.127 and 52.128.40.78, one message each, DKIM/SPF pass, provider action none. This is genuine provider-origin evidence through IMAP; no matching managed receipt has arrived. The original mailbox, encrypted credential, cursor and two-hour interval remain retained. No changeover completion or DNS removal was performed.

Independent public HTTPS checks verified **12 frontend assets** against the actual activated image, including index, manifest, index.css, scripts/styles/maps/fonts, MIME types and hashes. A missing static script returned 404. An initial driver read truncated the 26.6 MB source map at 16 MB; expected-length-bounded readback proved identical content and the corrected complete check passed. This was a harness limit, not a deployed asset mismatch.

### Backup failure discovered and repaired

The real dashboard exposed an overnight backup failure. Earlier cleanup had removed three regenerable image archives while leaving their checksum metadata. The backup correctly rejected this inconsistent cache. All three orphan records were moved into retained diagnostics; no integrity assertion was bypassed. AGENTS.md now requires archive/metadata-pair cleanup and a subsequent real backup/restore check. Failed attempt records remain preserved.

Fresh encrypted current snapshot **1e403916675ba8ee536e2b44f79692aab092dbb293ae257b9227866ebe763eff** verified at 11:40:02. A separate network-isolated restore verified all **185 PostgreSQL table counts**, manifest/file hashes, reporting spool integrity and its deliberate retained quarantine, enabled receiver mappings, paused owned test profile, transactional routing and SpamCop configuration. The restored mailbox key decrypted the restored Beacon credential and rejected another customer context. The backup warning cleared in Chrome.

Targeted cleanup removed only the obsolete 7a23bcd checkout after checking every container mount, retained Git commit and verified cloud recovery. Current dd6b289 and immediate fallback 21a4cc1 checkouts remain. Final EDCOM free space is **152.00 GiB**, above the 150 GiB reserve; Velocity was **9.08 GiB** in scheduled health. The temporary low-reserve warning during backup/build was retained in history and cleared after cleanup in the 11:45 scheduled result. No customer volumes, logs, original fallback installations or required backup cache were deleted.

The five owned disposable local containers, two fixture networks and synthetic IMAP volume were removed after retaining all receipts. Normal development services and the user's three existing Chrome tabs were preserved. No new live marketing sends or consent changes were made in this phase. Earlier public burner SMTP/end-to-end evidence remains distinct from this phase's new real IMAP replay and genuine Google report.

Private receipts are under /root/edcom-git/diagnostics/managed-dmarc-dd6b28994863 and .build/monitoring-live-acceptance. Source application changes are committed in dd6b289; the documentation checkpoint is separate. Remaining work is the managed-route provider evidence, coordinated DKIM rotation/manual DNS, provider enrolments, optional licensed Spamhaus integration, and Microsoft/Inbox-placement coverage.
