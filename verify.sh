#!/usr/bin/env bash
# Verify every file in this deposit against MANIFEST.sha256.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f MANIFEST.sha256 ]; then
  echo "MANIFEST.sha256 not found" >&2
  exit 1
fi
sha256sum -c MANIFEST.sha256
echo "OK: all files match MANIFEST.sha256"
