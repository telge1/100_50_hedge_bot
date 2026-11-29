#!/usr/bin/env bash
set -euo pipefail
REPO="/home/telgenbuescher/projects/pools+ob+delta_bot"
PY="${PY:-/home/telgenbuescher/miniconda3/bin/python3}"
export PYTHONPATH="$REPO/backtester/short/dashboard:${PYTHONPATH:-}"
mkdir -p "$REPO/results/mc4_live_publisher_v1/BNBUSDT"
cd "$REPO"
if [ -f "$REPO/results/mc4_live_publisher_v1/BNBUSDT/publisher.lock" ] && pgrep -af "run_mc4_live.py --symbol BNBUSDT" >/dev/null 2>&1; then
  echo "BNB MC4 publisher already running"; exit 1
fi
nohup "$PY" tools/mc4_multicoin_live_publisher_v1/run_mc4_live.py \
  --symbol BNBUSDT --catch-up --live --batch-size 50 --poll-sec 20 \
  >>"$REPO/results/mc4_live_publisher_v1/BNBUSDT/nohup.out" 2>&1 &
echo $! >"$REPO/results/mc4_live_publisher_v1/BNBUSDT/publisher.pid"
echo "Started BNB MC4 publisher pid=$(cat "$REPO/results/mc4_live_publisher_v1/BNBUSDT/publisher.pid")"
