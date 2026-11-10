#!/bin/sh
# Execute inside the Docker CLI driver with the source and /private/tmp mounts.
set -eu
UI_ROOT=/Users/admin/Documents/Docker/edcom-ce
UI_BUILD=/private/tmp/edcom-editor-build-20261110-final10
mkdir -p "$UI_BUILD"
docker stop edcom-client >/dev/null
trap 'docker start edcom-client >/dev/null' EXIT
if [ "${UI_REUSE_BUILD:-0}" != 1 ]; then
 docker run --rm --memory 1536m --cpus 2 --network none \
 -e NODE_OPTIONS='--openssl-legacy-provider --max-old-space-size=1280' \
 -v "$UI_ROOT/client/src:/client/src:ro" -v "$UI_ROOT/client/public:/client/public:ro" \
 -v "$UI_BUILD:/client/build" --entrypoint npm edcom/client run build
fi
test -s "$UI_BUILD/asset-manifest.json"
test -s "$UI_BUILD/index.html"
docker build --network none -f - -t edcom-ui-local:20261110-final10 "$UI_BUILD" < /private/tmp/edcom-ui-local.Dockerfile
for ui_name in edcom-ui-local-review edcom-ui-previous; do
 test "$(docker inspect -f '{{index .Config.Labels "edcom.fixture"}}' "$ui_name")" = ui-review
 docker rm -f "$ui_name" >/dev/null
done
sh "$UI_ROOT/dev/run_ui_candidate.sh"
