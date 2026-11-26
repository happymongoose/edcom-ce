# Server storage and DMARC operations

## Owner preferences recorded 13 November 2026

Aim for **about 150 GB free after updates** (150,000,000,000 bytes, approximately 139.7 GiB). This is a desired operating target, not permission to delete required data. Retain the active installation and **one previous installation** for immediate rollback. Additional directories remain only where an active job, mount, recovery hold or unreviewed change requires them. Report any shortfall rather than forcing the target.

The owner has standing approval for the required production database/files/recovery backup to the existing configured pCloud account before deployment. Integrity and isolated restore gates remain required.

## Regular release cleanup

Private tooling lives in `dev/release_tools/release_retention.py`. The server policy is `release-retention-policy.json`, with `enabled: true`, `target_free_bytes: 150000000000` and `previous_installations: 1`. The shared `dev/release_tools/retention-client.sh` hook is used by routine releases, both legacy Git maintenance backup modes, and direct `deploy.sh` deployments. It runs before deployment build/upload work and after verified completion. The four existing VS Code deployment tasks call these same entry points with the workspace as their working directory; their backup choices and labels are unchanged. Status, preflight, build-only, staging-only and backup-download-only commands do not invoke cleanup. Following a completed routine deployment retains its existing final-cleanup behaviour. Other installations remain opted out until their operator enables the policy.

Each run inventories the authoritative current release, its immediate predecessor, pending/held jobs, all Docker containers and their mounts. It can retire only obsolete reproducible Git checkouts, known stopped old release containers, unreferenced EDCOM application images, build-only images whose ownership is proven by archived clean-release receipts, and paired regenerable backup-image caches. Git source, active/fallback packages and images, production databases, files, queues, volumes, live configurations and actual backup payloads are excluded. Unknown containers, dirty/untracked checkouts and directories containing private configuration or uploads are retained. Failed-attempt logs and release receipts are copied to private retired-release diagnostics before a checkout is removed. No force image deletion or volume prune is allowed.

Maintenance holds the deployment, build-worker and backup-service locks. A manually applied plan requires its exact reviewed digest; state changes invalidate it. Image cache archives and checksum metadata retire together. A receipt records before/after free bytes and whether the desired target was met. After cache cleanup, the next real encrypted backup and independent restore must pass before deployment.

The dedicated `edcom-git-build` docker-container builder had a separate locked unused-cache cleanup on 13 November, retaining a maximum 4 GB of unused cache with 2 GB reserved. This was a logged one-off maintenance action, not a volume/image prune or an automatically repeated builder policy.

A maintenance handover records its prior commit before pausing services and binds the successful new runtime receipt to that predecessor. Cleanup refuses incomplete maintenance and mismatched ownership. A failure before deployment stops the command; a cleanup failure after success is reported separately, without rollback or a misleading backup-failure message. The tool installer requires and installs the shared client helper. Isolated release worktrees must copy `retention-client.sh` alongside `routine-client.sh`.

Historical builds whose checkout was retired need rebuilding from retained Git source before use. Only the active and immediate previous installation are intended to be directly runnable rollback packages. Failed-attempt and transport evidence remains retained.

## Local deployment-backup payload pruning

On 26 November 2026 the owner authorised removing redundant local backups whose verified snapshots remain on pCloud, leaving build caches and other storage alone, and enabling the same pruning on both deployment scripts.

`dev/release_tools/local_backup_retention.py` implements a separate backup-only allowlist. Its production opt-in policy is `local-backup-retention-policy.json` with `{"format":1,"enabled":true,"keep_recent_distinct_commits":3}`. The existing shared `retention-client.sh` hook calls it after successful deployment cleanup. This covers direct `deploy.sh`, both Git maintenance backup modes in `deploy-git.sh`, and routine Git releases via `routine-client.sh`. Staging, build-only, status and backup-download-only operations do not invoke it. A pruning failure is reported after deployment; it never rolls back a healthy release or restores/replays data.

Pruning keeps the newest verified capture for each of the latest three distinct commits, active/fallback release captures, explicit and in-flight recovery pins, pending jobs and mounted backups. Failed attempts, unknown or unverified captures, already-pruned/interrupted receipts and legacy plaintext/workstation-only captures are preserved. The production namespace and encrypted repository identity must match the configured account. Every candidate needs matching local manifest/receipt/verified-record identity, successful database/Redis/file/image verification, and a snapshot that is still listed in that repository.

Before deleting anything, the tool runs a current encrypted-repository data check, authenticates each candidate's remote manifest and hashes every local payload. It re-inventories under deployment/build/backup lifecycle locks; stale plans, changed files, changed pins, missing snapshots and symlink/traversal escapes fail closed. Only the six manifest-listed local payload files can be unlinked. Manifests, checksum lists, encrypted receipts, state and diagnostics remain in place, together with durable global and per-capture pruning receipts. Hard-linked image-cache archives and their metadata remain untouched. Cloud snapshots are never deleted by this tool. A later request to back up a previously pruned commit archives the old verified metadata before taking a fresh capture through the existing backup path.

This policy does not prune Docker/build caches, backup image caches, application data, original installers, recovery diagnostics or legacy backup directories. It does not change cloud retention. Detailed executed checks and before/after storage figures belong in the dated local-backup pruning acceptance record.

## Zombie processes

A zombie is an exited child whose parent has not collected its exit status. It does not hold a live process's memory or explain large disk use. Inspect its parent/container; killing the already-dead child cannot fix it. Use a child-reaping init for container processes that adopt orphaned children. Recreate services only through their normal safe handover, preserving queues and receiver state; do not restart live mail infrastructure merely to hide a warning.

## Plain-English DMARC findings

The DMARC view summarises reports whose reporting period ended in the last 14 days. Totals cover the matching deduplicated stored reports, not only the first 100 report cards. Reports can overlap and these are receiver claims, not unique delivered-message counts or Inbox-placement evidence.

Passing either aligned DKIM or aligned SPF is enough. Failures appear first, with affected counts and receiver-reported quarantine/rejection actions. Servers assigned to the account's published EDCOM routes are recognised; an unfamiliar IP is not automatically labelled an attacker or authorised in DNS. Check authentication for legitimate services and investigate unidentified sources, including forwarding, before changing policy. The summary never alters DNS, consent or sending settings.

## Raw DMARC email retention recommendation

Recommend deleting **successfully imported raw emails after 30 days**, while retaining parsed reports and processing receipts for analysis. Keep malformed, conflicting, out-of-scope or storage-failed messages available for investigation; never delete unprocessed reports or unrelated mail. Any implementation must verify ownership, receipt success and UID validity, and use selective UID deletion rather than a blanket expunge.

The current IMAP collector remains read-only: the owner's question about whether to delete old reports is not treated as an instruction to permanently delete that mailbox now. Managed reception already removes successfully processed raw spool mail and expires quarantined raw messages after seven days, retaining pending mail. Parsed results are separate from raw emails. A mailbox-retention change should be explicit and visible in its settings; the dedicated reply mailbox's immediate-delete policy does not apply to DMARC.
