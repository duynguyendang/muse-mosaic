#!/usr/bin/env bash
# Compose a trust-engine POLICY_DIR with the repo defaults plus every staged
# profile overlay (data/<profile>/policies), mirroring tests/conftest.py.
# Needed for local runs: trust-engine/policies alone lacks e.g. the retail
# product policy, so /metrics previews over product clusters fail closed
# with UNKNOWN_POLICY_VERSION.
#
# Usage: bash scripts/compose_policies.sh [output-dir]
# Prints the composed directory path on stdout.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
out="${1:-/tmp/muse-mosaic-policies}"
rm -rf "$out"
mkdir -p "$out"
cp -r "$root/trust-engine/policies/." "$out/"
for profile in retail-balanced analytical-mesh strict-bcbs239; do
  staged="$root/data/$profile/policies"
  if [ -d "$staged" ]; then
    cp -r "$staged/." "$out/"
  fi
done
echo "$out"
