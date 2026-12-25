#!/bin/bash
# Builds the website image and prints CHANGED:web if its contents changed.
set -euo pipefail
cd "$(dirname "$0")"
export BUILDX_NO_DEFAULT_ATTESTATIONS=1
fingerprint() { docker image inspect -f '{{.RootFS.Layers}}' jhoot/web:1 2>/dev/null || true; }
before=$(fingerprint)
docker build -q -t jhoot/web:1 . >/dev/null
[ "$before" = "$(fingerprint)" ] || echo "CHANGED:web"
