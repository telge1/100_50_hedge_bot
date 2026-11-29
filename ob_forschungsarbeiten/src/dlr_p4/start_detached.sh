#!/bin/bash
# Holds the single-instance lock for the life of the Python worker.
set -euo pipefail
ROOT="/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten"
cd "$ROOT"
mkdir -p "$ROOT/logs/dlr_p4" "$ROOT/state/dlr_p4" "$ROOT/state/dlr_p4/days" \
    "$ROOT/results/dlr_p4" "$ROOT/charts/dlr_p4" "$ROOT/reports" "$ROOT/audits"
exec 9>"$ROOT/state/dlr_p4/pipeline.lock"
if ! flock -n 9; then
    echo "DLR-P4 lock is already held" >&2
    exit 1
fi
export PYTHONUNBUFFERED=1
export PYTHONPATH="$ROOT:$ROOT/../backtester/short/dashboard"
export DLR_P4_LOCK_FD=9
echo $$ > "$ROOT/state/dlr_p4/pipeline.pid"
exec /home/telgenbuescher/miniconda3/bin/python -u "$ROOT/src/dlr_p4/run_pipeline.py"
