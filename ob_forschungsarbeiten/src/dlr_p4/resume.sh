#!/bin/bash
# Resume the detached worker from the last complete checkpoint. Does not refit a frozen model.
set -euo pipefail
ROOT="/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten"
PY="/home/telgenbuescher/miniconda3/bin/python"
STATE="$ROOT/state/dlr_p4/pipeline_state.json"
cd "$ROOT"
mkdir -p "$ROOT/logs/dlr_p4" "$ROOT/state/dlr_p4"
if [[ -f "$STATE" ]]; then
    status="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1])).get("pipeline_status",""))' "$STATE")"
    if [[ "$status" == "COMPLETE" ]]; then
        echo "DLR-P4 is already complete."
        exit 0
    fi
fi
touch "$ROOT/state/dlr_p4/pipeline.lock"
if ! flock -n "$ROOT/state/dlr_p4/pipeline.lock" -c true; then
    echo "DLR-P4 lock is already held. Not starting a second worker."
    exit 1
fi
launcher=(nice -n 19)
if command -v ionice >/dev/null 2>&1; then
    launcher=(ionice -c 3 "${launcher[@]}")
fi
setsid nohup "${launcher[@]}" bash "$ROOT/src/dlr_p4/start_detached.sh" \
    >> "$ROOT/logs/dlr_p4/pipeline.log" 2>&1 < /dev/null &
if command -v disown >/dev/null 2>&1; then
    disown || true
fi
echo "DLR-P4 resume requested."
