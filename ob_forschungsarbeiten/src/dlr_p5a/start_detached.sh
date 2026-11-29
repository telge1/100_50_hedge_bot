#!/bin/bash
set -euo pipefail
ROOT="/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten"
cd "$ROOT"
mkdir -p "$ROOT/logs/dlr_p5a" "$ROOT/state/dlr_p5a" \
    "$ROOT/results/dlr_p5a" "$ROOT/charts/dlr_p5a" "$ROOT/reports" "$ROOT/audits"
exec 9>"$ROOT/state/dlr_p5a/pipeline.lock"
if ! flock -n 9; then
    echo "DLR-P5A lock is already held" >&2
    exit 1
fi
export PYTHONUNBUFFERED=1
export PYTHONPATH="$ROOT:$ROOT/../backtester/short/dashboard"
export DLR_P5A_LOCK_FD=9
nice -n 19 nohup /home/telgenbuescher/miniconda3/bin/python -u "$ROOT/src/dlr_p5a/run_pipeline.py" \
    >> "$ROOT/logs/dlr_p5a/pipeline.log" 2>&1 &
echo $! > "$ROOT/state/dlr_p5a/pipeline.pid"
echo "started pid=$(cat "$ROOT/state/dlr_p5a/pipeline.pid")"