#!/usr/bin/env bash
# POOL-RECOVERY-P4 — emergency Port 3000 start only when systemd cannot be used.
# Prefer: systemctl --user restart dashboard.service
set -euo pipefail

REPO_ROOT="/home/telgenbuescher/projects/spread_recovery_hedge_short_dev"
DASH="${REPO_ROOT}/dashboard"
VENV_PY="${REPO_ROOT}/.venv/bin/python"
LOG="/tmp/dashboard_emergency_3000.log"

if command -v systemctl >/dev/null 2>&1 && systemctl --user cat dashboard.service >/dev/null 2>&1; then
  echo "Using canonical systemd restart (recommended)."
  systemctl --user daemon-reload
  systemctl --user restart dashboard.service
  sleep 4
  systemctl --user is-active dashboard.service
  curl -sS -o /dev/null -w "health=%{http_code}\n" http://127.0.0.1:3000/api/health
  exit 0
fi

OLD=$(ss -ltnp 2>/dev/null | awk '/:3000 /{gsub(/.*pid=/,""); gsub(/,.*/,""); print}')
if [ -n "${OLD}" ]; then
  kill "${OLD}" && sleep 2
fi

cd "${DASH}"

# Full pool-performance + HLM production flags (must match systemd_snapshot/).
export PYTHONPATH="${REPO_ROOT}:${DASH}:/home/telgenbuescher/projects/pools+ob+delta_bot:/home/telgenbuescher/projects/pools+ob+delta_bot/backtester/short"
export POOLS_OB_DELTA_BOT_ROOT="/home/telgenbuescher/projects/pools+ob+delta_bot"
export HISTORICAL_LMV2_BATCH_READER=1
export PHASE5S_COMPACT_BATCH_LOADER=1
export PHASE5S_MEMBER_PREFILL_REUSE_ENABLED=1
export PHASE5S_MEMBER_PREFILL_LOW_COPY_ENABLED=1
export PHASE5S_BATCH_PREFILL_DIRECT_LOOKUP=1
export RESEARCH_PANE_GZIP_ENABLED=1
export OB_V3_ON_DEMAND_ENABLE=true
export HLM_SIM_ENABLED=1
export HLM_LIVE_PREVIEW_ENABLED=1
export HLM_LIVE_V1_POLICY=1
export HLM_PRIVATE_READ_ENABLED=1
export HLM_CANONICAL_POOLS_ROOT="/home/telgenbuescher/projects/orders_hlm_dev"
export HLM_SIM_USER_DATA_DIR="${DASH}/research_charts/user_data/hlm_sim_prod_v1"
unset HLM_DEV_MODE HLM_DEV_USER_DATA_DIR
unset HLM_LIVE_MOCK_EXECUTION HLM_LIVE_USER_REAL_ARMED HLM_LIVE_REAL_WRITES
unset HLM_LIVE_ARMED HLM_EXIT_LIVE_ARMED HLM_WORKER_ALLOW_ORDER_WRITES

nohup "${VENV_PY}" app.py >>"${LOG}" 2>&1 &
sleep 4
ss -ltnp | awk '/:3000 /'
curl -sS -o /dev/null -w "health=%{http_code}\n" http://127.0.0.1:3000/api/health