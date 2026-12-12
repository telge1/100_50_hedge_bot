#!/usr/bin/env bash
# Install repo-local hooks (shared core.hooksPath applies to all linked worktrees).
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"
cd "${ROOT}"
CANONICAL_WT="${HLM_CANONICAL_WORKTREE:-/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev}"
chmod +x .githooks/pre-commit 2>/dev/null || true
git config core.hooksPath .githooks
HOOKS_ORIGIN="$(git config --local --show-origin --get core.hooksPath 2>/dev/null || true)"
echo "core.hooksPath=$(git config --get core.hooksPath)"
echo "hooksPath origin: ${HOOKS_ORIGIN:-unknown}"
echo "resolved hook: $(git rev-parse --git-path hooks/pre-commit)"
echo "HLM pre-commit in this worktree: $(test -f .githooks/pre-commit && echo present || echo missing)"
echo "HLM canonical guard script: $(test -f "${CANONICAL_WT}/hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py" && echo present || echo missing)"
git worktree list --porcelain | awk '/^worktree /{wt=$2} /^branch /{print "worktree " wt " branch " $2}'