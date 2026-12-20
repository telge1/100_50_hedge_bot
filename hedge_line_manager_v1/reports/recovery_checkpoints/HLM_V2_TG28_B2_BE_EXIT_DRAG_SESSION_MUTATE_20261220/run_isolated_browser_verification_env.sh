#!/usr/bin/env bash
# Isolated DEV browser verification environment (no production; mock exchange only).
# Preserves HLM_DEV_USER_DATA_DIR via harness --root → _configure_env(ud).
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
TOOLS="$REPO_ROOT/hedge_line_manager_v1/tools"
NODE="${NODE:-/home/telgenbuescher/.nvm/versions/node/v22.12.0/bin/node}"
export HLM_E2E_PYTHON="${HLM_E2E_PYTHON:-$REPO_ROOT/dashboard/.venv_test/bin/python3}"
export HLM_DEV_MODE=1
export HLM_DEV_POOLS_ROOT="${HLM_DEV_POOLS_ROOT:-/home/telgenbuescher/projects/orders_hlm_dev}"
export HLM_LIVE_PREVIEW_ENABLED=1
export HLM_SIM_ENABLED=1
export HLM_TEST_ALLOW_EXCHANGE_MOCK=1
export HLM_LIVE_READINESS_MOCK=1
export HLM_E2E_REGISTRY_SETUP="${HLM_E2E_REGISTRY_SETUP:-hlm-tg26-integrated-e2e}"
# V2 REST port ON breaks ColsFakeOM.fetch_positions_direct shape during live_prepare.
unset HLM_V2_BYBIT_REST_PORT
export TG26_QA_CANDIDATE_SHA="${TG26_QA_CANDIDATE_SHA:-$(git -C "$REPO_ROOT" rev-parse --short HEAD)}"
cd "$TOOLS"
export NODE_PATH="$TOOLS/node_modules${NODE_PATH:+:$NODE_PATH}"
if [[ $# -eq 1 && "$1" == *.mjs && "$1" != /* ]]; then
  exec "$NODE" "$1"
fi
exec "$NODE" "$@"