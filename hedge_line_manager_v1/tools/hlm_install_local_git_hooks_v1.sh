#!/usr/bin/env bash
# Install repo-local hooks for this worktree only (does not modify global git config).
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"
cd "${ROOT}"
chmod +x .githooks/pre-commit 2>/dev/null || true
git config core.hooksPath .githooks
echo "core.hooksPath=$(git config --get core.hooksPath)"
echo "HLM pre-commit guard: $(test -f .githooks/pre-commit && echo installed || echo missing)"