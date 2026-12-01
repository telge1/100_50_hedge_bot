#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DASH="$ROOT/dashboard"
VENVD="${HLM_DEV_VENV:-/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/.venv}"
ENV_FILE="${HLM_DEV_ENV_FILE:-$DASH/.env.hlm_dev}"
if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing $ENV_FILE — copy from dashboard/config/hlm_dev.env.example" >&2
  exit 1
fi
set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a
ORDERS_ROOT="${HLM_DEV_POOLS_ROOT:-/home/telgenbuescher/projects/orders_hlm_dev}"
export PYTHONPATH="${ORDERS_ROOT}:$ROOT:$DASH:${ORDERS_ROOT}/backtester/short:${ORDERS_ROOT}/backtester/short/dashboard:/home/telgenbuescher/projects/trading_research_platform"
cd "$DASH"
exec "$VENVD/bin/python" app.py