#!/bin/bash
ROOT="/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten"
PIDF="$ROOT/state/dlr_p5a/pipeline.pid"
if [[ -f "$PIDF" ]]; then
    kill "$(cat "$PIDF")" 2>/dev/null || true
fi