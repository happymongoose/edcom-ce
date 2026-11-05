#!/usr/bin/env bash
# Renew one link certificate and reload the serving proxy after validation.
set -euo pipefail
umask 077
[[ $# -ge 1 && $# -le 2 ]] || { echo "Usage: $0 domain [--dry-run]" >&2; exit 2; }
domain="${1,,}"
[[ "$domain" =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ && "$domain" == *.* && "$domain" != *..* ]] || exit 2
[[ $# == 1 || "$2" == --dry-run ]] || exit 2
[[ $EUID == 0 ]] || { echo "Run as root." >&2; exit 1; }
CWD="$(cd "$(dirname "$0")" && pwd)"
state="${EDCOM_LINK_CERTBOT_STATE:-$CWD/data/letsencrypt}"
challenge="${EDCOM_LINK_CHALLENGE_ROOT:-$CWD/data/letsencrypt-challenge}"
destination="${EDCOM_LINK_CERT_DESTINATION:-$CWD/config/linkcerts}"
image="certbot/certbot@sha256:bc93cb710b413e6b456d622f9b0133b3e109c0a78c2ed9976af43d209b0a1805"
[[ -d "$state/live/$domain" && -d "$challenge" && -d "$destination" ]] || {
  echo "Certificate state, HTTP challenge directory or destination is missing." >&2; exit 1;
}
exec 9>"$state/renew-$domain.lock"
flock -n 9 || { echo "Renewal already running." >&2; exit 1; }
args=(renew --cert-name "$domain" --webroot --webroot-path /acme --non-interactive)
[[ $# == 1 ]] || args+=(--dry-run)
docker run --rm -v "$state:/etc/letsencrypt" -v "$challenge:/acme" "$image" "${args[@]}"
if [[ $# == 2 ]]; then
  echo "Renewal dry run passed; serving certificates were not replaced."
  exit
fi
cert="$state/live/$domain/fullchain.pem"
key="$state/live/$domain/privkey.pem"
openssl x509 -in "$cert" -noout -checkhost "$domain" >/dev/null
openssl x509 -in "$cert" -noout -checkend 0 >/dev/null
[[ "$(openssl x509 -in "$cert" -pubkey -noout | openssl sha256)" == "$(openssl pkey -in "$key" -pubout | openssl sha256)" ]] || {
  echo "Certificate and private key do not match." >&2; exit 1;
}
target_cert="$destination/$domain.certificate_chain.crt"
target_key="$destination/$domain.private.key"
if cmp -s "$cert" "$target_cert" && cmp -s "$key" "$target_key"; then
  echo "Certificate unchanged; no reload required."
  exit
fi
install -m 644 "$cert" "$target_cert.new"
install -m 600 "$key" "$target_key.new"
mv "$target_cert.new" "$target_cert"
mv "$target_key.new" "$target_key"
if docker inspect edcom-destination-callback-public >/dev/null 2>&1; then
  for container in edcom-destination-callback-public edcom-destination-callback-proxy; do
    docker exec "$container" nginx -t -c /callback.conf
  done
  for container in edcom-destination-callback-public edcom-destination-callback-proxy; do
    docker exec "$container" nginx -s reload -c /callback.conf
  done
else
  "$CWD/restart.sh"
fi
echo "Renewed link certificate installed."
