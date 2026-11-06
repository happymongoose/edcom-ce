#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
AUDIT_TEMP="$(mktemp -d /private/tmp/edcom-deliverability-audit.XXXXXX)"
trap 'rm -rf "$AUDIT_TEMP"' EXIT
# Reuse the existing isolated fixture runner, changing only the final command.
python3 - "$ROOT" "$AUDIT_TEMP/contacts.sh" <<'PY'
from pathlib import Path
import sys
root=Path(sys.argv[1])
text=(root/"dev/run_webhook_inbox_tests.sh").read_text()
text=text.replace('ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"','ROOT='+repr(str(root)))
text=text.replace('cd /test', 'export PYTHONPATH=/devtools\n    cd /test')
text=text.replace('python -m unittest -v $TEST_MODULES','python -m unittest -v $TEST_MODULES\n      python /devtools/deliverability_audit/probe_contacts.py')
Path(sys.argv[2]).write_text(text)
PY
set +e
TEST_MODULES="test_list_feed test_contact_remove test_automation_email_events test_automation_exit_enforcement test_transactional test_webhook_inbox" \
 CACHE_IMAGE=redis:7.2-alpine bash "$AUDIT_TEMP/contacts.sh"
CONTACTS_STATUS=$?
set -e
python3 "$ROOT/dev/deliverability_audit/prepare_velocity.py" "$ROOT" "$AUDIT_TEMP/velocity"
set +e
docker run --rm --network none --tmpfs /conf --tmpfs /root/.cache \
 -v "$AUDIT_TEMP/velocity:/probe:ro" -w /probe \
 --entrypoint go golang:1.26-alpine3.24 test -v -count=1 -timeout=60s ./...
VELOCITY_STATUS=$?
set -e
printf 'Contact audit exit: %s; Velocity audit exit: %s\n' "$CONTACTS_STATUS" "$VELOCITY_STATUS"
if [[ "$CONTACTS_STATUS" != 0 || "$VELOCITY_STATUS" != 0 ]]; then exit 1; fi
