#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
ENV_FILE="${HLM_DEV_ENV_FILE:-$ROOT/dashboard/.env.hlm_dev}"
if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi
export HLM_DEV_MODE=1
export HLM_PRIVATE_READ_ENABLED="${HLM_PRIVATE_READ_ENABLED:-1}"
export HLM_DEV_POOLS_ROOT="${HLM_DEV_POOLS_ROOT:-/home/telgenbuescher/projects/pools+ob+delta_bot}"
CRED_PROBE="$HLM_DEV_POOLS_ROOT/research/manual_long_box_live_sync_v1/order_settings/env/.env.local"
if [[ ! -f "$CRED_PROBE" ]]; then
  ALT="/home/telgenbuescher/projects/pools+ob+delta_bot/research/manual_long_box_live_sync_v1/order_settings/env/.env.local"
  if [[ -f "$ALT" ]]; then
    export HLM_DEV_POOLS_ROOT="/home/telgenbuescher/projects/pools+ob+delta_bot"
  fi
fi
PY="${HLM_DEV_VENV:-/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/.venv}/bin/python"
if [[ ! -x "$PY" ]]; then
  PY="$(command -v python3)"
fi
exec "$PY" "$ROOT/hedge_line_manager_v1/worker/hlm_worker_main.py" "$@"