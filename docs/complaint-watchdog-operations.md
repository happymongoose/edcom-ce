# Independent complaint watchdog

The watchdog runs on the EDCOM host through systemd, outside Falcon, Celery and
the application scheduler. Native exposes only a source-restricted SSH forced
command that returns aggregate measurements. The dedicated key cannot run an
arbitrary command, forward ports or open a terminal. Its host key and machine
identity are pinned. SMTP credentials remain on EDCOM only, as requested.

Checks run every five minutes, with up to twenty seconds of jitter. Two matching
observations confirm a changed condition. Checks cover Native availability,
unconfigured provider complaint trust, retained complaint reports, feedback older
than fifteen minutes, active Microsoft S775 backoff, and EDCOM complaint receipts
that are held or stale. A failed/incomplete probe is a problem, not a healthy
measurement. Bounded scans fail closed and never inspect retained message bodies.
Held complaint outbox records/batches are covered too; unreadable held feedback
is flagged for review because its event type cannot safely be established.

Alerts go through the saved Postmark transactional stream to
`simon@happymongoose.co.uk`. There are no routine success emails. Opening and
recovery notices have a fifteen-minute minimum spacing, unchanged problems get
at most a daily reminder, and all notices are capped at four per rolling day.
Suppressed notices remain pending; they are not recorded as sent. SMTP acceptance
does not establish inbox placement. Failed SMTP submissions remain retryable.

## Installed files

- `/usr/local/lib/edcom/complaint_watchdog.py`: same source on both hosts.
- `/etc/edcom-complaint-watchdog.json`: root-only configuration; contains the
  Postmark credential on EDCOM, never on Native.
- `/etc/edcom-complaint-watchdog/`: private identity and pinned host key files.
- `/var/lib/edcom-complaint-watchdog/state.json`: private atomic incident state.
- `edcom-complaint-watchdog.service` and `.timer`: enabled on EDCOM only.

Run `systemctl status edcom-complaint-watchdog.timer` and
`journalctl -u edcom-complaint-watchdog.service` on EDCOM. Logs contain no raw
reports, recipients, signed tracking URLs or SMTP credentials. Probe keys belong
to this monitor; preserve the exact forced-command/source restrictions when
restoring SSH access.

The private recovery bundle under EDCOM's existing backed-up configuration mount
includes source, units, configuration and restricted access material. Restore
private files as root with their recorded modes; never put that bundle in Git or
serve it through public storage. Validate the pinned machine/host identities
after a host replacement, then run the service and observe an ordinary timer tick.

## Explicit remaining boundaries

EDCOM-host failure cannot send these alerts: the user selected EDCOM-only email
credentials. Probe-only Native has no independent mail transport. A separate
external uptime service would be needed to cover the EDCOM host itself.

An empty complaint inbox is not proof of health. A burner ARF verifies transport
and fixture-bound processing, not Microsoft/Yahoo provenance. Genuine provider
acceptance remains pending until an authenticated provider report establishes
the signing domain and retained identity headers. Do not guess trusted signing
domains or trust a copied From address. Unknown reports stay private and held.
See [format research](complaint-report-formats.md), including Gmail's separate
aggregate reporting model.

## Focused regression commands

Run `python3 -m unittest -v test_complaint_watchdog` with `dev/` mounted as the
working directory in the project Python test container. Run `go test ./sender`
from an isolated copy of `velocity/` in the project Go test container. The backend
receipt/suppression/admission/log tests require the disposable Docker DB/cache
runner; never point those tests at a live database.
