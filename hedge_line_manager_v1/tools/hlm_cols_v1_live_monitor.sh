#!/usr/bin/env bash
# COLS V1 — read-only live monitor (drawing assign, preview drag, native trigger amend). No writes.
set -euo pipefail
ROOT="${HLM_PROJECT_ROOT:-/home/telgenbuescher/projects/spread_recovery_hedge_short_dev}"
AUDIT_GLOB="$ROOT/dashboard/research_charts/user_data/hlm_live_real_audit_v1/*_live_real_audit.jsonl"
DRAG_AUDIT="$ROOT/dashboard/research_charts/user_data/hlm_entry_drag_audit_v1"
echo "=== HLM COLS V1 live monitor (READ-ONLY) ==="
echo "Worker: $ROOT/dashboard/research_charts/user_data/hlm_worker/status.json"
echo "Native amend flags: HLM_HEDGE_STOP_NATIVE_AMEND=1, HLM_PARTIAL_TP_NATIVE_AMEND=1"
echo "Close Rest flags (when deployed): HLM_CLOSE_REST_EXECUTION_ENABLED=1, HLM_CLOSE_REST_NATIVE_AMEND=1"
echo "Re-Hedge flags (when deployed): HLM_REHEDGE_EXECUTION_ENABLED=1, HLM_REHEDGE_NATIVE_AMEND=1"
MAINPID=$(systemctl --user show dashboard.service -p MainPID --value 2>/dev/null || echo "")
if [ -n "$MAINPID" ] && [ -r "/proc/$MAINPID/environ" ]; then
  tr '\0' '\n' < "/proc/$MAINPID/environ" | rg '^HLM_(HEDGE_STOP_NATIVE_AMEND|PARTIAL_TP_NATIVE_AMEND|CLOSE_REST_EXECUTION_ENABLED|CLOSE_REST_NATIVE_AMEND|REHEDGE_EXECUTION_ENABLED|REHEDGE_NATIVE_AMEND)=' || echo "WARN: expected HLM amend/close-rest/rehedge flags missing"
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
echo "--- journal (assign / preview / native amend / close rest / re-hedge / timing, last 80) ---"
journalctl --user -u dashboard.service -n 800 --no-pager 2>/dev/null \
  | rg -i 'assign|deferred_hlm|preview.drag|native_trigger|triggerPrice|hedge_stop_amend|entry_amend_timing|line_submit|hedge_open|hedge_fill|execution_fault|/v5/order/amend|close_rest|hedge_close_25_fill|partial_tp_fill|close_rest_auto_v1|initial_close_rest|CLOSE_REST|hedge_close_rest|flat_position_reconcile|re_hedge|rehedge|REHEDGE|rehedge_qty|hedge_qty_only|native_rehedge|OVER_HEDGE|drawing_ownership|close_rest_fill' \
  | tail -80 || true
echo "--- audit jsonl (hedge / partial TP / close rest / re-hedge / timing, last 40) ---"
for f in $AUDIT_GLOB; do
  [ -f "$f" ] || continue
  echo "# $f"
  rg -i 'native_trigger_amend|native_rehedge|trigger_price|hedge_conditional_trigger_amend|hedge_conditional_qty_amend|hedge_qty_only|hedge_dispatch|partial_tp|hedge_close_25|close_rest|close_rest_auto_v1|re_hedge|rehedge|REHEDGE|rehedge_coordination|rehedge_qty_amend|close_rest_cancel|OVER_HEDGE|confirm|order_id|qty_exchange|trigger_unchanged|actual_exchange_writes|flat_reconcile|drawing_ownership|ENTRY_POSITION_FLAT|execution_timing|close_rest_fill' "$f" 2>/dev/null | tail -40 || true
done
echo "--- hedge cancel position decision (audit, last 25) ---"
for f in $AUDIT_GLOB; do
  [ -f "$f" ] || continue
  echo "# $f"
  rg 'hedge_cancel_position_decision' "$f" 2>/dev/null | tail -25 || true
done
echo "--- journal (hedge cancel position / long_position_state, last 40) ---"
journalctl --user -u dashboard.service -n 1200 --no-pager 2>/dev/null \
  | rg -i 'hedge_cancel_position_decision|hedge_cancel_blocked|long_position_state|cancel_on_long_flat|no_confirmed_long|allow_hedge_open_cancel' \
  | tail -40 || true
echo "--- re-hedge qty amend latency hints (audit execution_timing + qty fields, last 15) ---"
for f in $AUDIT_GLOB; do
  [ -f "$f" ] || continue
  rg -i 'execution_timing|hedge_conditional_qty_amend|rehedge_qty_amend|close_rest_fill|order_id.*qty|prior_qty|new_qty|trigger_price' "$f" 2>/dev/null | tail -15 || true
done
if [ -d "$DRAG_AUDIT" ]; then
  echo "--- entry drag audit (last file tail) ---"
  ls -1t "$DRAG_AUDIT"/*.jsonl 2>/dev/null | head -1 | xargs -r tail -15
fi