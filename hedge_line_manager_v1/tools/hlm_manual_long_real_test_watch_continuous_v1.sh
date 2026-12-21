#!/usr/bin/env bash
# READ_ONLY continuous monitor — manual REAL LONG (baee881d). No exchange writes.
set -uo pipefail
REPO="${HLM_REPO_ROOT:-/home/telgenbuescher/projects/spread_recovery_hedge_short_dev}"
OBS="$REPO/dashboard/research_charts/user_data/hlm_observability_v1"
TRACE="$REPO/dashboard/research_charts/user_data/hlm_execution_trace_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_e2e_execution_trace.jsonl"
SESSION="$REPO/dashboard/research_charts/user_data/hlm_live_real_exec_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json"
SETUP_ID="hlm-dogeusdt-baee881d-live"
LOG="${HLM_MONITOR_LOG:-$REPO/hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_AUTHORIZED_REAL_START_LIFECYCLE_DEV_VERIFIED_20261219/manual_long_monitor_live_20261219.log}"
EXPECTED_TG="${HLM_EXPECTED_TRADE_GENERATION:-17}"

ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }
emit() { echo "[$(ts)] $*" | tee -a "$LOG"; }
has() { echo "$1" | grep -qF "$2"; }

opening_writes_blocked_json_true() {
  local line="$1"
  printf '%s' "$line" | python3 - <<'PY' 2>/dev/null || return 1
import json, sys

def walk(o):
    if isinstance(o, dict):
        if o.get("opening_writes_blocked") is True:
            return True
        return any(walk(v) for v in o.values())
    if isinstance(o, list):
        return any(walk(v) for v in o)
    return False

line = sys.stdin.read()
if not line.strip():
    raise SystemExit(1)
try:
    doc = json.loads(line)
except json.JSONDecodeError:
    raise SystemExit(1)
raise SystemExit(0 if walk(doc) else 1)
PY
}

DETECTED_TG=""
REPORTED_CLEAN=0
REPORTED_ENTRY=0
REPORTED_SM=0
REPORTED_HEDGE_AUTH=0
REPORTED_HEDGE_SUBMIT=0
REPORTED_TP_AUTH=0
REPORTED_TP_SUBMIT=0

tg_match() {
  local line="$1"
  if [ -z "$DETECTED_TG" ]; then return 0; fi
  echo "$line" | grep -qE "\"trade_generation\"[[:space:]]*:[[:space:]]*${DETECTED_TG}([^0-9]|$)"
}

detect_tg_from_session() {
  [ -f "$SESSION" ] || return 1
  python3 - <<'PY' 2>/dev/null || return 1
import json, os
p = os.environ["SESSION"]
d = json.load(open(p))
active = bool(d.get("real_session_active"))
tg = d.get("trade_generation")
if active and tg is not None:
    print(int(tg))
PY
}

detect_tg_from_line() {
  local line="$1"
  echo "$line" | grep -oE '"trade_generation"[[:space:]]*:[[:space:]]*[0-9]+' | head -1 | grep -oE '[0-9]+$' || true
}

process_line() {
  local label="$1"
  local line="$2"
  [[ "$line" == *"$SETUP_ID"* ]] || return 0

  if [ -z "$DETECTED_TG" ]; then
    local cand
    cand=$(detect_tg_from_line "$line" || true)
    if [ -n "$cand" ] && [ "$cand" -ge 1 ] 2>/dev/null; then
      if [ "$cand" = "$EXPECTED_TG" ] || [[ "$line" == *real_clean_start* ]] || [[ "$line" == *MAIN_LONG_OPEN* ]] || [[ "$line" == *real_session_active*true* ]]; then
        DETECTED_TG="$cand"
        emit "GENERATION_DETECTED trade_generation=$DETECTED_TG (expected $EXPECTED_TG) source=$label"
      fi
    fi
  fi

  tg_match "$line" || return 0

  if [[ "$line" == *real_clean_start_applied* ]] || [[ "$line" == *initialize_authorized* ]] || [[ "$line" == *hlm_exit_reconciliation_active*cleared* ]]; then
    [ "$REPORTED_CLEAN" = 1 ] || { emit "MILESTONE clean_start_applied line=$label"; REPORTED_CLEAN=1; }
  fi
  if opening_writes_blocked_json_true "$line"; then
    emit "ALERT opening_writes_blocked_true $label ${line:0:200}"
  fi

  if [[ "$line" == *entry_submit_classified* ]] && [[ "$line" == *ORDER_CONFIRMED* ]]; then
    [ "$REPORTED_ENTRY" = 1 ] || { emit "MILESTONE LONG_FILL_CONFIRMED $label"; REPORTED_ENTRY=1; }
  fi

  if [[ "$line" == *central_state_dual_write_transition* ]] || [[ "$line" == *main_state_transition* ]]; then
    if [[ "$line" == *S9_EXIT_RECONCILIATION* ]]; then
      emit "ALERT FIRST_SM_OR_S9 S9_EXIT_RECONCILIATION $label ${line:0:280}"
      REPORTED_SM=1
    elif [[ "$line" == *S3_LONG_CONFIRMED* ]] || [[ "$line" == *S2_ENTRY* ]] || [[ "$line" == *S4_HEDGE* ]]; then
      [ "$REPORTED_SM" = 1 ] || { emit "MILESTONE FIRST_SM_TRANSITION $label ${line:0:280}"; REPORTED_SM=1; }
    fi
  fi

  if has "$line" "HEDGE_OPEN_50"; then
    if has "$line" 'decision": "authorized"'; then
      [ "$REPORTED_HEDGE_AUTH" = 1 ] || { emit "MILESTONE HEDGE_OPEN_50_AUTHORIZED $label"; REPORTED_HEDGE_AUTH=1; }
    fi
    if has "$line" "coordinator_action_not_allowed" || has "$line" 'decision": "denied"'; then
      emit "ALERT HEDGE_OPEN_50_DENIED $label ${line:0:240}"
    fi
  fi

  if has "$line" "strategy_hedge" || has "$line" "hedge_open"; then
    if has "$line" 'actual_exchange_writes": 1' || has "$line" 'actual_exchange_writes": 1,'; then
      [ "$REPORTED_HEDGE_SUBMIT" = 1 ] || { emit "MILESTONE HEDGE_OPEN_EXCHANGE_WRITE_CONFIRMED $label"; REPORTED_HEDGE_SUBMIT=1; }
    fi
  fi

  if has "$line" "initial_long_tp_sync"; then
    if has "$line" "coordinator_initial_long_tp_sync_not_allowed" || has "$line" 'decision": "blocked"'; then
      emit "ALERT INITIAL_LONG_TP_BLOCKED $label ${line:0:240}"
    fi
    if has "$line" '"submitted": true' || has "$line" 'actual_exchange_writes": 1'; then
      [ "$REPORTED_TP_SUBMIT" = 1 ] || { emit "MILESTONE INITIAL_LONG_TP_SUBMITTED_CONFIRMED $label"; REPORTED_TP_SUBMIT=1; }
    fi
  fi

  if has "$line" '"level": "ERROR"' || has "$line" '"level": "CRITICAL"'; then
    emit "ALERT LOG_ERROR $label ${line:0:300}"
  fi
  if [[ "$line" == *bybit_response* ]] && [[ "$line" == *wall_ms* ]]; then
    emit "TIMING $label ${line:0:220}"
  fi
  if [[ "$line" == *execution_timing* ]]; then
    emit "TIMING $label ${line:0:220}"
  fi
}

watch_one() {
  local path="$1" label="$2"
  [ -f "$path" ] || return 0
  tail -n 0 -F "$path" 2>/dev/null | while IFS= read -r line; do
    process_line "$label" "$line"
  done
}

emit "MONITOR_START READ_ONLY setup=$SETUP_ID expected_tg=$EXPECTED_TG"
export SESSION
while true; do
  if [ -z "$DETECTED_TG" ]; then
    tg=$(SESSION="$SESSION" detect_tg_from_session || true)
    if [ -n "$tg" ]; then
      DETECTED_TG="$tg"
      emit "GENERATION_DETECTED trade_generation=$DETECTED_TG (from active session file)"
    fi
  fi
  sleep 2
done &
POLL_PID=$!

watch_one "$OBS/state_machine.log" "state_machine" &
watch_one "$OBS/trading_manager.log" "trading_manager" &
watch_one "$OBS/strategy_entry.log" "strategy_entry" &
watch_one "$OBS/strategy_hedge.log" "strategy_hedge" &
watch_one "$OBS/order_execution.log" "order_execution" &
watch_one "$OBS/hlm_error.log" "hlm_error" &
watch_one "$OBS/hlm_app.log" "hlm_app" &
watch_one "$TRACE" "e2e_trace" &

wait