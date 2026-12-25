#!/bin/bash
# Builds the given compose services on this node and prints which images actually changed.
#   bash k8s/build-node.sh api controller telephony
# Docker's layer cache makes an unchanged service a no-op, so only real changes are redeployed.
# "Changed" compares the image's layers and start command, because Docker gives every rebuild
# a new image ID even when nothing in it changed.
set -euo pipefail
cd "$(dirname "$0")/.."
export BUILDX_NO_DEFAULT_ATTESTATIONS=1
fingerprint() { docker image inspect -f '{{.RootFS.Layers}} {{.Config.Cmd}} {{.Config.Entrypoint}} {{.Config.Env}}' "$1" 2>/dev/null || true; }
declare -A before
for s in "$@"; do before[$s]=$(fingerprint "jhoot/$s:1"); done
docker compose build "$@" >/tmp/jhoot-build.log 2>&1 || { tail -n 25 /tmp/jhoot-build.log; exit 1; }
for s in "$@"; do
  [ "${before[$s]}" = "$(fingerprint "jhoot/$s:1")" ] || echo "CHANGED:$s"
done
echo "BUILD_OK"
