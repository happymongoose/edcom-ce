#!/bin/sh
# Run inside the Docker CLI driver; leaves a loopback-only local review candidate.
set -eu
UI_ROOT=/Users/admin/Documents/Docker/edcom-ce
UI_EXTRACT=/private/tmp/edcom-ui-extracted-visual-final-6-canonical
UI_PREVIOUS=/private/tmp/edcom-ui-build-20261109
UI_IMAGE=edcom-ui-local:20261109
mkdir -p "$UI_EXTRACT"
UI_EXTRACT_ID=$(docker create --network none --entrypoint true "$UI_IMAGE")
trap 'docker rm -f "$UI_EXTRACT_ID" >/dev/null 2>&1 || true' EXIT
# Extraction verifies the actual image, rather than assuming COPY succeeded.
docker cp "$UI_EXTRACT_ID:/usr/share/nginx/html/." "$UI_EXTRACT/"
for ui_volume in next-html previous-html shared-static certs fixture; do
  docker volume create --label edcom.fixture=ui-review "edcom-ui-$ui_volume-20261109" >/dev/null
done
docker run --rm --memory 256m --network none \
 -v "$UI_ROOT:/workspace:ro" -v "$UI_EXTRACT:/candidate:ro" -v "$UI_PREVIOUS:/previous:ro" -v /private/tmp:/results \
 -v edcom-ui-next-html-20261109:/next-html -v edcom-ui-previous-html-20261109:/previous-html \
 -v edcom-ui-shared-static-20261109:/shared-static -v edcom-ui-certs-20261109:/certs -v edcom-ui-fixture-20261109:/fixture \
 --entrypoint python edcom/api-dev /workspace/dev/stage_ui_candidate.py
start_ui() {
 ui_name=$1;ui_root=$2;ui_alias=$3
 shift 3
 docker run -d --name "$ui_name" --label edcom.fixture=ui-review --memory 128m --cpus 0.5 \
 --network edcom_default --network-alias "$ui_alias" --user 101:101 --group-add 101 \
 --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp:size=32m,uid=101,gid=101,mode=1777 \
 -v "$ui_root:/usr/share/nginx/html:ro" -v edcom-ui-shared-static-20261109:/usr/share/nginx/html/static:ro \
 -v edcom-ui-certs-20261109:/certs:ro -v edcom-ui-fixture-20261109:/fixture:ro \
 -v "$UI_ROOT/data/buckets/images:/usr/share/nginx/html/i:ro" "$@" \
 --entrypoint nginx "$UI_IMAGE" -c /fixture/nginx.conf -g 'daemon off;' >/dev/null
}
verify_ui() {
 docker run --rm --memory 128m --network edcom_default -v "$UI_ROOT:/workspace:ro" -v "$UI_EXTRACT:/candidate:ro" \
  -v "$UI_PREVIOUS:/previous:ro" -v /private/tmp:/results --entrypoint python edcom/api-dev /workspace/dev/verify_ui_candidate.py "$1"
}
start_ui edcom-ui-previous edcom-ui-previous-html-20261109 edcom-ui-previous.fixture.invalid
start_ui edcom-ui-preflight edcom-ui-next-html-20261109 edcom-ui-candidate.fixture.invalid
# Retry only startup readiness; digest/MIME/404 mismatches fail immediately later.
ui_attempt=0
until docker exec edcom-ui-preflight wget -q -O /dev/null http://127.0.0.1:8080/index.html; do
 ui_attempt=$((ui_attempt+1)); [ "$ui_attempt" -lt 15 ] || exit 1; sleep 1
done
verify_ui before-activation
docker rm -f edcom-ui-preflight >/dev/null
start_ui edcom-ui-local-review edcom-ui-next-html-20261109 edcom-ui-candidate.fixture.invalid -p 127.0.0.1:13001:8080
ui_attempt=0
until docker exec edcom-ui-local-review wget -q -O /dev/null http://127.0.0.1:8080/index.html; do
 ui_attempt=$((ui_attempt+1)); [ "$ui_attempt" -lt 15 ] || exit 1; sleep 1
done
verify_ui after-activation
docker exec edcom-ui-local-review nginx -t -c /fixture/nginx-http.conf
docker inspect --format '{{.Image}} user={{.Config.User}} read-only={{.HostConfig.ReadonlyRootfs}} capabilities-dropped={{.HostConfig.CapDrop}}' edcom-ui-local-review
printf 'Local review: http://localhost:13001\n'
