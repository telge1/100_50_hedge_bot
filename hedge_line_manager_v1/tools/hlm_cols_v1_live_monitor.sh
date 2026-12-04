#!/usr/bin/env bash
# COLS V1 — read-only live monitor (drawing assign, preview drag, native trigger amend). No writes.
set -euo pipefail
ROOT="${HLM_PROJECT_ROOT:-/home/telgenbuescher/projects/spread_recovery_hedge_short_dev}"
AUDIT_GLOB="$ROOT/dashboard/research_charts/user_data/hlm_live_real_audit_v1/*_live_real_audit.jsonl"
DRAG_AUDIT="$ROOT/dashboard/research_charts/user_data/hlm_entry_drag_audit_v1"
echo "=== HLM COLS V1 live monitor (READ-ONLY) ==="
echo "Worker: $ROOT/dashboard/research_charts/user_data/hlm_worker/status.json"
echo "Native amend flag expected: HLM_HEDGE_STOP_NATIVE_AMEND=1"
MAINPID=$(systemctl --user show dashboard.service -p MainPID --value 2>/dev/null || echo "")
if [ -n "$MAINPID" ] && [ -r "/proc/$MAINPID/environ" ]; then
  tr '\0' '\n' < "/proc/$MAINPID/environ" | rg '^HLM_HEDGE_STOP_NATIVE_AMEND=' || echo "WARN: native amend flag missing"
fi
echo "--- worker / WS ---"
STATUS="$ROOT/dashboard/research_charts/user_data/hlm_worker/status.json"
if [ -f "$STATUS" ]; then
  python3 - <<'PY' "$STATUS"
import json, sys
d = json.load(open(sys.argv[1]))
print("worker_online:", d.get("worker_online"))
ws = d.get("ws") or {}
print("ws connected:", ws.get("connected"), "authenticated:", ws.get("authenticated"))
print("last_execution_fault:", d.get("last_execution_fault"))
PY
fi
echo "--- journal (assign / preview / native amend / timing, last 50) ---"
journalctl --user -u dashboard.service -n 400 --no-pager 2>/dev/null \
  | rg -i 'assign|deferred_hlm|preview.drag|native_trigger|triggerPrice|hedge_stop_amend|entry_amend_timing|line_submit|hedge_open|execution_fault|/v5/order/amend' \
  | tail -50 || true
echo "--- audit jsonl (native amend / hedge dispatch, last 25) ---"
for f in $AUDIT_GLOB; do
  [ -f "$f" ] || continue
  echo "# $f"
  rg -i 'native_trigger_amend|trigger_price|hedge_conditional_trigger_amend|hedge_dispatch|confirm|order_id|actual_exchange_writes' "$f" 2>/dev/null | tail -25 || true
done
if [ -d "$DRAG_AUDIT" ]; then
  echo "--- entry drag audit (last file tail) ---"
  ls -1t "$DRAG_AUDIT"/*.jsonl 2>/dev/null | head -1 | xargs -r tail -15
fi