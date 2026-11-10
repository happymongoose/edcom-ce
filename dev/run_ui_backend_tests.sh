#!/bin/sh
# Invoke in the Docker CLI driver; never attach to the development database.
set -eu
UI_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
UI_NETWORK="edcom-ui-tests-$$-$(date +%s)"
UI_DB=""; UI_CACHE=""; UI_API=""
cleanup() {
  for ui_id in "$UI_API" "$UI_DB" "$UI_CACHE"; do
    if [ -n "$ui_id" ]; then docker rm -fv "$ui_id" >/dev/null; fi
  done
  docker network rm "$UI_NETWORK" >/dev/null
}
docker network create --internal --label edcom.fixture=ui-overhaul "$UI_NETWORK" >/dev/null
trap cleanup EXIT INT TERM
UI_DB=$(docker run -d --memory 512m --cpus 1 --network "$UI_NETWORK" --network-alias database \
  --label edcom.fixture=ui-overhaul -v "$UI_ROOT/schema:/docker-entrypoint-initdb.d:ro" \
  --entrypoint docker-entrypoint.sh edcom/database-dev postgres)
UI_CACHE=$(docker run -d --memory 96m --cpus 0.5 --network "$UI_NETWORK" --network-alias cache \
  --label edcom.fixture=ui-overhaul redis:7.2-alpine)
ui_attempt=0
until docker exec "$UI_DB" pg_isready -h 127.0.0.1 -U edcom >/dev/null 2>&1; do
  ui_attempt=$((ui_attempt+1)); [ "$ui_attempt" -lt 60 ] || exit 1; sleep 1
done
docker exec "$UI_DB" createdb -U edcom progress_fixture
UI_API=$(docker create --memory 768m --cpus 1 --network "$UI_NETWORK" --label edcom.fixture=ui-overhaul \
  -e postgres_conn=postgres://edcom:edcom@database:5432/edcom -e PYTHONPATH=/:/devtools:/workspace \
  -e EDCOM_UI_DISPOSABLE_TEST=1 -e EDCOM_DISPOSABLE_VOLUME_CHECK=1 \
  -e EDCOM_DISPOSABLE_PROGRESS_TEST=1 -e EDCOM_DISPOSABLE_ONLINE_TEST=1 \
  -e PROGRESS_TEST_DSN=postgres://edcom:edcom@database:5432/progress_fixture \
  -e EDCOM_UI_REAL_NATIVE_CALLER=1 -e EDCOM_REAL_COUPLED_FIXTURE=1 -e EDCOM_ISOLATED_VELOCITY_FIXTURE=1 -e EDCOM_FIXTURE_DKIM=1 \
  -e UI_TRANSPORT="${UI_TRANSPORT:-}" -e UI_TEST_MODULES="${UI_TEST_MODULES:-}" -e UI_LINK_ACTION_KIND="${UI_LINK_ACTION_KIND:-bulk}" \
  -v "$UI_ROOT/api:/api:ro" -v "$UI_ROOT/scripts:/scripts:ro" -v "$UI_ROOT/test:/test:ro" \
  -v "$UI_ROOT:/workspace:ro" -v "$UI_ROOT/dev:/devtools:ro" -v "$UI_ROOT/data/setup:/setup:ro" \
  -v "$UI_ROOT/config/crontab:/config/crontab:ro" --tmpfs /logs:size=64m --tmpfs /buckets:size=128m \
  --mount type=bind,src=/private/tmp,dst=/ui-results,readonly -v /private/tmp:/results \
  --tmpfs /conf:size=8m --tmpfs /mail:size=64m \
  --entrypoint sh "${UI_API_IMAGE:-edcom-remediation/api-template-security-tests}" -c '
    set -eu
    mkdir -p /buckets/data /buckets/images /buckets/blocks /buckets/transfer
    python /scripts/run_db_migrations.py
    cd /workspace/test
    python setup.py
    printf "Executing fixture mode: %s\n" "$UI_TRANSPORT"
    if [ "$UI_TRANSPORT" = addr ]; then
      python /devtools/deliverability_audit/run_coupled_service.py /ui-results/edcom-ui-velocity
    elif [ "$UI_TRANSPORT" = lists ]; then
      python /devtools/deliverability_audit/run_coupled_priority_load.py /ui-results/edcom-ui-velocity
    elif [ "$UI_TRANSPORT" = link-actions ]; then
      python /devtools/deliverability_audit/run_coupled_link_actions.py /ui-results/edcom-ui-velocity
    elif [ -n "$UI_TRANSPORT" ]; then
      exit 2
    elif [ -n "$UI_TEST_MODULES" ]; then
      for ui_module in $UI_TEST_MODULES; do set -- "$@" "$ui_module.py"; done
      python -m pytest -q --disable-warnings "$@"
    else
      python -m pytest -q --disable-warnings
    fi
  ')
docker start -a "$UI_API"
docker inspect --format '{{json .State}}' "$UI_API"
exit "$(docker inspect -f '{{.State.ExitCode}}' "$UI_API")"
