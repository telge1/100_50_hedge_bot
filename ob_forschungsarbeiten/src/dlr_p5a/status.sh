#!/bin/bash
ROOT="/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten"
PIDF="$ROOT/state/dlr_p5a/pipeline.pid"
STATE="$ROOT/state/dlr_p5a/pipeline_state.json"
if [[ -f "$PIDF" ]] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then
    echo "DLR-P5A worker running pid=$(cat "$PIDF")"
else
    echo "DLR-P5A worker not running"
fi
if [[ -f "$STATE" ]]; then
    python3 - <<'PY'
import json
from pathlib import Path
p = Path("/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten/state/dlr_p5a/pipeline_state.json")
print(json.dumps(json.loads(p.read_text()), indent=2)[:2000])
PY
fi
tail -n 5 "$ROOT/logs/dlr_p5a/pipeline.log" 2>/dev/null || true