#!/usr/bin/env bash
# Reconstruct candidate bytes from approved diff + frozen original (no exchange).
set -euo pipefail
CKPT="$(cd "$(dirname "$0")/.." && pwd)"
ORIG="${HLM_FROZEN_ORIGINAL_RC:-$CKPT/original/research_charts.js}"
DIFF="$CKPT/manifests/approved_unified.diff"
EXPECTED_CAND="e12a754f32866bcac5bd4835418b159dc3a8e55fe056253a19d100e222f1e56c"
EXPECTED_ORIG="42b4ef43e98b5a6975421caef9e540404051c2deaa7caa39a37437aadb8cff94"
TMP="$(mktemp)"
cleanup() { rm -f "$TMP"; }
trap cleanup EXIT
test -f "$ORIG" && test -f "$DIFF"
sha_orig="$(sha256sum "$ORIG" | awk '{print $1}')"
test "$sha_orig" = "$EXPECTED_ORIG"
patch "$ORIG" "$DIFF" -o "$TMP"
sha_cand="$(sha256sum "$TMP" | awk '{print $1}')"
test "$sha_cand" = "$EXPECTED_CAND"
echo "VERIFY_C02_DIFF_RECONSTRUCT_OK"