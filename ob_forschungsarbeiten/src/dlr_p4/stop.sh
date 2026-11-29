#!/bin/bash
# Stop only the DLR-P4 worker and children whose command line belongs to it.
set -euo pipefail
ROOT="/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten"
PID_FILE="$ROOT/state/dlr_p4/pipeline.pid"
if [[ ! -f "$PID_FILE" ]]; then
    echo "No DLR-P4 pid file."
    exit 0
fi
pid="$(tr -cd '0-9' < "$PID_FILE")"
if [[ -z "$pid" || ! -r "/proc/$pid/cmdline" ]]; then
    echo "DLR-P4 worker is not running."
    exit 0
fi
cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline")"
if [[ "$cmd" != *"run_pipeline.py"* ]]; then
    echo "PID $pid is not the DLR-P4 runner. Not stopping it."
    exit 1
fi
children=()
for entry in /proc/[0-9]*; do
    child="${entry##*/}"
    [[ "$child" == "$pid" ]] && continue
    stat="$(<"$entry/stat")" || continue
    ppid="$(awk '{print $4}' <<<"$stat")"
    if [[ "$ppid" == "$pid" ]]; then
        child_cmd="$(tr '\0' ' ' < "$entry/cmdline" 2>/dev/null || true)"
        if [[ "$child_cmd" == *"dlr_p4"* || "$child_cmd" == *"run_pipeline.py"* ]]; then
            children+=("$child")
        fi
    fi
done
kill -TERM "$pid"
for child in "${children[@]:-}"; do
    [[ -n "$child" ]] && kill -TERM "$child" 2>/dev/null || true
done
for _ in 1 2 3 4 5 6 7 8 9 10; do
    if ! kill -0 "$pid" 2>/dev/null; then
        echo "DLR-P4 worker $pid stopped."
        exit 0
    fi
    sleep 1
done
echo "DLR-P4 worker $pid did not exit within 10 seconds."
exit 1
