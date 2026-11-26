# Local backup payload pruning

26 November 2026. Implemented, installed and executed on the production EDCOM host. No application deployment or restart was required.

The owner explicitly authorised removing older local backups whose snapshots exist on pCloud, leaving other storage including build caches alone, and adding guarded automatic pruning to both deployment scripts. The existing release-retention policy remains separate; it was not run as part of this cleanup.

## Executed cleanup

The reviewed production plan selected 18 redundant local captures. The tool authenticated the configured production pCloud namespace/repository, checked that the snapshots remain present, ran `restic check --read-data`, read back each remote manifest, verified every local payload checksum, and rechecked the plan under deployment/build/backup locks before unlinking any payload.

Only the six manifest-listed payload files in each selected capture were removed. Manifests, checksum lists, encrypted receipts, state files, diagnostics and durable per-capture/global pruning receipts remain. Explicit recovery pins, active/fallback references, pending jobs, mounted backups, recent recovery points, failed/unverified attempts and legacy captures without the required encrypted proof were retained.

| Observation | Result |
|---|---:|
| Local captures pruned | 18 |
| Free space before | 79,326,380,032 bytes (79.3 GB) |
| Free space after | 135,800,700,928 bytes (135.8 GB) |
| Space recovered | 56,474,320,896 bytes (56.5 GB / 52.6 GiB) |
| Disk usage | 69% → 46% |
| Cloud snapshots deleted | 0 |
| Encrypted pre-update snapshots still listed on pCloud | 29 |

Independent before/after comparison confirmed all ten backup image-cache files retained their inode, size and modification time; checksum-metadata bytes matched. The same 16 running container identities remained. The pruning allowlist contains no build-cache, image-cache, Docker-image, volume, application-data or installer path. No cache pruning command was executed.

A post-cleanup plan found zero additional candidates. The installed `--maintain` command was then run again as an idempotence check, with zero captures removed. The application API still identifies commit `9ce2fe00784f2da6a34c2d2e02f925548388a7f3`. The normal signed host-health service completed after cleanup at 18:51:59 UTC with exit status zero.

The preferred 150 GB reserve remains 14.2 GB above the resulting free space. The owner's instruction to retain build caches and other storage was honoured; additional cleanup was not used to force that target.

## Automatic deployment behaviour

Production opt-in policy: `/root/edcom-git/local-backup-retention-policy.json`, format one, enabled, retaining the latest three distinct verified commits. The newest capture for each of those commits is retained alongside active/fallback captures and explicit/in-flight pins. Further protected or unverified recovery material can mean more than three payload sets remain.

The shared `dev/release_tools/retention-client.sh` invokes `local_backup_retention.py --maintain` after successful deployment cleanup. This covers direct `deploy.sh`, both maintenance backup modes of `deploy-git.sh`, and routine Git releases through `routine-client.sh`. Staging/build/status/download-only modes do not invoke pruning. A pruning failure is reported separately after deployment; it does not roll back the healthy application or restore/replay production data. The pruning tests are included in `run_deployment_checks.sh` for future releases.

The tools were installed using the normal private-tool installer. Previous tools were retained in `/root/edcom-git/tool-upgrades/1795718798255922953` and `/root/edcom-git/tool-upgrades/1795719138578863533`. Both installations reported `application_services_changed=false`; the Git hook remains build-only. Installed hashes for seven changed source/test files matched local tested bytes in both `tools/` and `dev/release_tools/`. Private deployment tooling remains intentionally Git-ignored; this documentation records its installed behaviour without adding private operational files to the application source.

## Verification

Final Docker checks passed 104 tests: routine client (28), direct/Git maintenance deployment tooling (40), release retention (17), private installer (7), and backup-payload pruning/lifecycle (12). Tests cover missing cloud snapshots, cloud/data-integrity failures, mismatched manifests, corrupt local payloads, changed pins/plans, symlink/traversal escapes, mounted and pending-job holds, preservation of hard-linked image caches and checksum metadata, durable interrupted-deletion receipts, retry idempotence, distinct recovery points, and fresh capture after a commit's old local payloads were pruned. Tests of both actual deployment scripts verify pruning follows successful activation and does not run on staging/status paths; a post-activation pruning failure never triggers abort/rollback.

Tests ran in disposable Docker containers with networking disabled. The first attempt used a nonexistent container mount path; another test image lacked Bash. The supported deployment CLI image supplied the required environment, and all final tests passed without weakening safety assertions. Shell syntax checks and `git diff --check` passed. vexp does not index the ignored private tools; the executed Docker tests and installed hash comparisons provide their verification.

Evidence retained:

- Production exact plan: `/root/edcom-git/local-backup-prune-plan-20261126.json`.
- Production removal receipt: `/root/edcom-git/local-backup-prune-receipts/1795719077650442576.json`.
- Production run log: `/root/edcom-git/local-backup-prune-run-20261126.log`.
- Before/cache/container inventory: `/root/edcom-git/local-backup-prune-before-20261126.json`.
- Post-cleanup plan and idempotent maintenance log: `/root/edcom-git/local-backup-prune-after-plan-20261126.json`, `/root/edcom-git/local-backup-prune-maintenance-check-20261126.log`.
- Docker regression log: `/private/tmp/edcom-local-backup-pruning-complete-20261126.log`.

No new production restore or application cutover was performed. Current encrypted repository integrity was verified before deletion; original per-capture database/Redis/file/image verification records remain. The next actual deployment exercising the installed hook is future acceptance, separately from the completed script tests and production command/idempotence checks.
