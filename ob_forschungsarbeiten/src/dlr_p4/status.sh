#!/bin/bash
# Read-only status. A stale heartbeat is not treated as a live process.
set -euo pipefail
ROOT="/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten"
PY="/home/telgenbuescher/miniconda3/bin/python"
STATE="$ROOT/state/dlr_p4/pipeline_state.json"
PID_FILE="$ROOT/state/dlr_p4/pipeline.pid"
pid=""
if [[ -f "$PID_FILE" ]]; then
    pid="$(tr -cd '0-9' < "$PID_FILE")"
fi
alive=0
if [[ -n "$pid" && -r "/proc/$pid/cmdline" ]]; then
    cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline")"
    if [[ "$cmd" == *"run_pipeline.py"* ]]; then
        alive=1
    fi
fi
"$PY" - "$STATE" "$pid" "$alive" <<'PY'
import json, sys
from datetime import datetime, timezone
from pathlib import Path
state_path, pid, alive = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
state = {}
if Path(state_path).is_file():
    state = json.loads(Path(state_path).read_text())
stored = state.get("pipeline_status") or "UNKNOWN"
if alive:
    worker = stored
elif stored == "COMPLETE":
    worker = "COMPLETE"
elif stored in {"FAILED", "BLOCKED", "PAUSED_RESOURCE_LIMIT", "INTERRUPTED"}:
    worker = stored
else:
    worker = "INTERRUPTED"
def show(label, value):
    print(f"{label} {value if value is not None else ''}")
remaining = state.get("estimated_remaining_seconds")
remaining_text = "ESTIMATED_RUNTIME_PENDING_BENCHMARK" if remaining is None else str(remaining)
cal = int(state.get("calibration_days_completed") or 0)
val = int(state.get("validation_days_completed") or 0)
done = cal + val
ni = ""
if alive and pid:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("Nice:"):
                ni = line.split()[1]
    except OSError:
        ni = ""
uptime = ""
if alive and pid:
    try:
        stat_text = Path(f"/proc/{pid}/stat").read_text()
        proc_start = int(stat_text.rsplit(")", 1)[1].split()[19])
        hz = 100
        boot = float(Path("/proc/uptime").read_text().split()[0])
        seconds = max(0, int(boot - proc_start / hz))
        uptime = f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
    except (OSError, IndexError, ValueError):
        uptime = ""
print("DLR-P4 STATUS")
print()
show("Worker status:", worker)
show("Worker PID:", pid if alive else "")
show("Process uptime:", uptime)
show("Current phase:", state.get("current_phase"))
show("Current date:", state.get("current_date"))
show("Current step:", state.get("current_step"))
print(f"Calibration progress: {cal}/10")
print(f"Validation progress: {val}/20")
print(f"Overall progress: {done}/30")
print(f"Overall progress percentage: {done / 30 * 100:.1f}")
show("Downloaded data:", state.get("download_bytes_total"))
show("Current RAM:", state.get("current_rss_bytes"))
show("Peak RAM:", state.get("peak_rss_bytes"))
show("CPU priority:", ni)
show("Last heartbeat UTC:", state.get("last_heartbeat_utc"))
show("Elapsed time:", state.get("elapsed_seconds"))
show("Estimated remaining time:", remaining_text)
show("Errors:", state.get("error_count"))
show("Last error:", state.get("last_error"))
show("Log file:", "/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten/logs/dlr_p4/pipeline.log")
show("Final report:", state.get("final_report_path"))
show("Export ZIP:", state.get("export_zip_path"))
PY
