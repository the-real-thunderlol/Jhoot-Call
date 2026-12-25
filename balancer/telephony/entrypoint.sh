#!/bin/sh
set -e
: "${ARI_PASSWORD:?}"
ARI_BIND="${ARI_BIND:-0.0.0.0}"
MAX_CALL_SECONDS="${MAX_CALL_SECONDS:-300}"
for f in ari.conf http.conf extensions.conf; do
  sed -i \
    -e "s|__ARI_PASSWORD__|$ARI_PASSWORD|g" \
    -e "s|__ARI_BIND__|$ARI_BIND|g" \
    -e "s|__MAX_CALL_SECONDS__|$MAX_CALL_SECONDS|g" \
    "/etc/asterisk/$f"
done
exec asterisk -f
