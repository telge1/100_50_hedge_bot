#!/usr/bin/env bash
# Mandatory fail-closed guard before HLM production byte-deploy (no runtime writes).
set -euo pipefail
CANONICAL_WT="${HLM_CANONICAL_WORKTREE:-/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev}"
GUARD="${CANONICAL_WT}/hedge_line_manager_v1/tools/hlm_canonical_deployment_preflight_v1.py"
if [[ ! -f "${GUARD}" ]]; then
  echo "HLM production deploy preflight missing: ${GUARD}" >&2
  exit 2
fi
if [[ $# -lt 1 ]]; then
  echo "usage: $0 --candidate-sha <sha> [--authorized-sha …] [--checkpoint …] [--manifest-sha256 …] [--v2-client-byte-deploy|--v2-mixed-byte-deploy] [--deploy-verify-phase pre|post] …" >&2
  exit 2
fi
SOURCE_ROOT="${HLM_V2_WORKTREE:-/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev}"
for arg in "$@"; do
  if [[ "$arg" == "--v2-client-byte-deploy" || "$arg" == "--v2-mixed-byte-deploy" ]]; then
    SOURCE_ROOT="${HLM_V2_WORKTREE:-/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev}"
    break
  fi
done
python3 "${GUARD}" --mode production --source-root "${SOURCE_ROOT}" "$@"