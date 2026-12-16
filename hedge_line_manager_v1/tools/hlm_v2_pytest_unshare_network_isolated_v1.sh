#!/usr/bin/env bash
# Enforceable offline network isolation for HLM V2 pytest (loopback-only namespace).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PY="${HLM_REGRESSION_PYTHON:-python3}"
if ! unshare -rn true 2>/dev/null; then
  echo "HLM_NETWORK_ISOLATION_BLOCKED: unshare -rn unavailable"
  exit 2
fi
export HLM_FORBID_LIVE_EXCHANGE_WRITES=1
export HLM_TEST_ALLOW_EXCHANGE_MOCK=1
export HLM_AUDIT_READ_ONLY=1
export HLM_TEST_ISOLATION_ACTIVE=1
unset HLM_LIVE_REAL_EXEC_DATA_DIR
export PYTHONPATH="${ROOT}/src:${ROOT}/dashboard:${ROOT}"
exec unshare -rn bash -c '
  ip link set dev lo up 2>/dev/null || true
  exec "$@"' _ "$PY" -m pytest "$@" --tb=line