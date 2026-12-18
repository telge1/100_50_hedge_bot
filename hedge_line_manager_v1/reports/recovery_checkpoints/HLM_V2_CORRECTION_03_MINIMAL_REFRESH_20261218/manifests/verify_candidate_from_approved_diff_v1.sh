#!/usr/bin/env bash
set -euo pipefail
CKPT="$(cd "$(dirname "$0")/.." && pwd)"
ORIG="${HLM_FROZEN_ORIGINAL_HLM:-$CKPT/original/hlm_hedge_manager_v1.js}"
DIFF="$CKPT/manifests/approved_unified.diff"
EXPECTED_CAND="d953cc4d3533cb6ad584e29392516ceda02aed8a2913ff6b765565b5c0056c6d"
EXPECTED_ORIG="9bd40d1a9cd4545bf805f13540f47c27bf2fbf5ab961be7d2968387683a27f44"
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
test "$(sha256sum "$ORIG" | awk '{print $1}')" = "$EXPECTED_ORIG"
patch "$ORIG" "$DIFF" -o "$TMP"
test "$(sha256sum "$TMP" | awk '{print $1}')" = "$EXPECTED_CAND"
echo VERIFY_C03_DIFF_RECONSTRUCT_OK