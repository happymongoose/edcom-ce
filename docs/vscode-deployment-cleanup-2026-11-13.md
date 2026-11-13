# VS Code deployment cleanup acceptance — 13 November 2026

The four existing EDCOM deployment tasks now invoke guarded release cleanup before deployment build/upload work and after verified completion, using the same scripts as terminal invocation. Task labels, backup modes and destinations are unchanged. Their working directory is explicitly `${workspaceFolder}`.

Covered entry points: `deploy-git.sh --release`, `--release-no-backup`, `--deploy`, `--deploy-local-backup`, and direct `deploy.sh`. The shared private helper is `dev/release_tools/retention-client.sh`. Status, preflight, build-only, staging-only and backup-download-only commands do not invoke cleanup. Following a completed routine release retains its existing final cleanup.

The existing opt-in server policy retains active plus one previous release and the ideal 150,000,000,000-byte free-space target. Runtime data/configuration, mounted files, backups, held work and unknown resources remain protected. Builder-cache pruning is still the previously documented one-off, not newly automated.

Maintenance captures the previous release before quiescing and records the exact completed runtime receipt. Cleanup accepts that bound handover, rejects mismatches and blocks unfinished maintenance. Cleanup failure before deployment stops work; failure after completion is reported separately and does not request rollback or falsely claim backup download failure. The installer requires the shared helper and preserves previous tooling for recovery.

## Executed verification

- 39 generic/legacy deployment configuration, workstation and recovery tests.
- 22 Git build/receive tests.
- 17 retention, 28 routine client/task mapping, 42 routine release, 6 installer and 70 migrated-deployment tests.
- Total **224 passed**, also run through direct entrypoints without `PYTHONPATH`, matching server build invocation. Shell syntax and `git diff --check` passed.
- Isolated fake SSH/Docker/Git workflows executed actual scripts, covering both maintenance backup modes, cleanup ordering, corrupt backup rejection, status/build/stage/download exclusions, and cleanup failure before/after successful activation. Fixtures never connected to production.
- Updated private support tools installed successfully with `application_services_changed: false`; prior tools retained at `/root/edcom-git/tool-upgrades/1794606682595453670`.
- Live read-only preview: active `a5b14513d4183d179a40e4574720f68469980121`, previous `44bd504fcaabf5b9f81f5a46f6e35cab7980f560`, zero proposed checkout/container/image deletions, 150 GB soft target retained. Receipt: `diagnostics/vscode-cleanup-preview-20261113.json`. Installed helper/retention/maintenance SHA-256 hashes matched local source.

No production application deployment, service restart, cleanup apply, live database change or email send was performed to test these task changes. The VS Code application UI was not launched; task configuration was parsed and the referenced script paths/arguments were exercised in controlled fixtures. Existing unrelated untracked documents were preserved. The repository index points to Beacon rather than EDCOM; actual EDCOM source and Docker tests were used.
