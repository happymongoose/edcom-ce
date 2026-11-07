#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NETWORK="edcom-coupled-velocity-$$-$RANDOM"
DB_ID=""; CACHE_ID=""; API_ID=""
cleanup() {
  for id in "$API_ID" "$DB_ID" "$CACHE_ID"; do [[ -z "$id" ]] || docker rm -fv "$id" >/dev/null; done
  docker network rm "$NETWORK" >/dev/null
}
docker network create --internal "$NETWORK" >/dev/null
trap cleanup EXIT
DB_ID=$(docker run -d --memory 2g --network "$NETWORK" --network-alias database -v "$ROOT/schema:/docker-entrypoint-initdb.d:ro" --entrypoint docker-entrypoint.sh edcom/database-dev postgres)
CACHE_ID=$(docker run -d --network "$NETWORK" --network-alias cache redis:7.2-alpine)
for _ in {1..60}; do docker exec "$DB_ID" pg_isready -h 127.0.0.1 -U edcom >/dev/null 2>&1 && break; sleep 1; done
docker exec "$DB_ID" pg_isready -h 127.0.0.1 -U edcom
API_ID=$(docker create --memory 2g --network "$NETWORK" \
  -e postgres_conn=postgres://edcom:edcom@database:5432/edcom \
  -e EDCOM_PRIORITY_RESTART="${EDCOM_PRIORITY_RESTART:-0}" -e EDCOM_DISPOSABLE_VOLUME_CHECK=1 -e EDCOM_REAL_COUPLED_FIXTURE=1 \
  -e EDCOM_ISOLATED_VELOCITY_FIXTURE=1 -e EDCOM_FIXTURE_DKIM=1 -e EDCOM_FIXTURE_CUSTOM_HEADERS="${EDCOM_FIXTURE_CUSTOM_HEADERS:-0}" \
  -v "$ROOT/api:/api:ro" -v "$ROOT/scripts:/scripts:ro" -v "$ROOT/test:/test:ro" \
  -v "$ROOT/dev:/devtools:ro" -v "$ROOT/data/setup:/setup:ro" \
  -v /private/tmp/edcom-priority-velocity-arm64:/velocity-tested:ro -v /private/tmp:/results \
  --tmpfs /logs --tmpfs /buckets --tmpfs /mail --tmpfs /conf \
  --entrypoint sh edcom-remediation/api-dmarc-tests -c '
    set -eu
    mkdir -p /buckets/data /buckets/images /buckets/blocks /buckets/transfer
    python /scripts/run_db_migrations.py
    cd /test
    python setup.py
    python /devtools/deliverability_audit/run_coupled_priority_load.py /velocity-tested
  ')
docker start -a "$API_ID"
exit "$(docker inspect -f '{{.State.ExitCode}}' "$API_ID")"
