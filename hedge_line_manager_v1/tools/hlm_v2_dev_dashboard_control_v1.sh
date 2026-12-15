#!/usr/bin/env bash
# HLM V2 operator DEV dashboard — isolated mock runtime (ports 3224/3225 default).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
HARNESS="$REPO_ROOT/dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py"
STATE_DIR="${HLM_V2_OPERATOR_DEV_STATE_DIR:-/tmp/hlm_v2_operator_dev_dashboard}"
RUNTIME_ROOT="$STATE_DIR/runtime"
PORT="${HLM_V2_OPERATOR_DEV_PORT:-3224}"
PID_FILE="$STATE_DIR/dashboard.pid"
LOG_FILE="$STATE_DIR/dashboard.log"
PY_BIN="${HLM_E2E_PYTHON:-python3}"

usage() {
  cat <<EOF
Usage: $(basename "$0") [--port N] <start|stop|status|reset [long|short]>

  DEV dashboard (mock exchange, transport guard on) at http://127.0.0.1:<port>
  Default port: 3224 (use HLM_V2_OPERATOR_DEV_PORT=3225 for second instance)
  State: $STATE_DIR
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port)
      PORT="${2:?}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      break
      ;;
  esac
done

CMD="${1:-}"
shift || true

export_operator_env() {
  export POOLS_OB_DELTA_BOT_ROOT="${POOLS_OB_DELTA_BOT_ROOT:-/home/telgenbuescher/projects/pools+ob+delta_bot}"
  export PYTHONPATH="$REPO_ROOT:$REPO_ROOT/dashboard${PYTHONPATH:+:$PYTHONPATH}"
  export HLM_AUDIT_READ_ONLY=1
  export HLM_FORBID_LIVE_EXCHANGE_WRITES=1
  export HLM_V2_E2E_TRANSPORT_GUARD=1
  export HLM_E2E_COMPACT_PANEL=1
  export HLM_E2E_OPERATOR_WORKFLOW=1
  export HLM_E2E_REAL_START=1
  export HLM_LIVE_PREVIEW_ENABLED=1
  export HLM_LIVE_READINESS_MOCK=1
  export HLM_TEST_ALLOW_EXCHANGE_MOCK=1
  export HLM_DEV_MODE=1
  export HLM_LIVE_USER_REAL_ARMED=1
  export HLM_LIVE_REAL_WRITES=1
  export HLM_HEDGE_EXECUTION_ENABLED=1
  export HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg
  export HLM_AUTONOMOUS_OBSERVE_ONLY=0
  export HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION=1
  export HLM_OBSERVABILITY_LOG_ROOT="${HLM_OBSERVABILITY_LOG_ROOT:-$REPO_ROOT/dashboard/research_charts/user_data/hlm_observability_v1}"
  export HLM_OBSERVABILITY_ENABLE_FILES=1
  export HLM_OBSERVABILITY_RETENTION_ENABLE=1
  export HLM_OBSERVABILITY_RETENTION_DAYS=14
  export HLM_E2E_OPERATOR_PRESET="${HLM_E2E_OPERATOR_PRESET:-long}"
  if [[ "$HLM_E2E_OPERATOR_PRESET" == "short" ]]; then
    export HLM_E2E_REGISTRY_SETUP=hlm-dogeusdt-operator-dev-short
  else
    export HLM_E2E_REGISTRY_SETUP=hlm-dogeusdt-operator-dev-long
  fi
}

wait_health() {
  local base="http://127.0.0.1:${PORT}"
  local end=$((SECONDS + 30))
  while ((SECONDS < end)); do
    if curl -fsS "${base}/api/health" 2>/dev/null | grep -q '"ok"[[:space:]]*:[[:space:]]*true'; then
      return 0
    fi
    sleep 0.25
  done
  echo "health check failed for ${base}/api/health (see $LOG_FILE)" >&2
  return 1
}

cmd_start() {
  mkdir -p "$STATE_DIR" "$RUNTIME_ROOT"
  if [[ -f "$PID_FILE" ]]; then
    local old_pid
    old_pid="$(cat "$PID_FILE")"
    if kill -0 "$old_pid" 2>/dev/null; then
      echo "already running pid=$old_pid port=$PORT"
      exit 1
    fi
    rm -f "$PID_FILE"
  fi
  export_operator_env
  : >"$LOG_FILE"
  nohup "$PY_BIN" "$HARNESS" --port "$PORT" --root "$RUNTIME_ROOT" >>"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  wait_health
  echo "started pid=$(cat "$PID_FILE") url=http://127.0.0.1:${PORT}"
}

cmd_stop() {
  if [[ ! -f "$PID_FILE" ]]; then
    echo "not running (no pid file)"
    exit 0
  fi
  local pid
  pid="$(cat "$PID_FILE")"
  if kill -0 "$pid" 2>/dev/null; then
    kill "$pid" || true
    for _ in $(seq 1 40); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.1
    done
    kill -9 "$pid" 2>/dev/null || true
  fi
  rm -f "$PID_FILE"
  echo "stopped"
}

cmd_status() {
  local base="http://127.0.0.1:${PORT}"
  if curl -fsS "${base}/api/health" 2>/dev/null; then
    echo ""
    if [[ -f "$PID_FILE" ]]; then
      echo "pid_file=$(cat "$PID_FILE") log=$LOG_FILE"
    fi
    exit 0
  fi
  echo "dashboard not healthy on ${base}/api/health" >&2
  exit 1
}

cmd_reset() {
  local preset="${1:-long}"
  preset="$(echo "$preset" | tr '[:upper:]' '[:lower:]')"
  case "$preset" in
    long|short) ;;
    *)
      echo "preset must be long or short" >&2
      exit 2
      ;;
  esac
  local base="http://127.0.0.1:${PORT}"
  curl -fsS -X POST "${base}/api/research/e2e/reset" \
    -H "Content-Type: application/json" \
    -d "{\"preset\":\"${preset}\"}"
  echo ""
}

case "$CMD" in
  start) cmd_start ;;
  stop) cmd_stop ;;
  status) cmd_status ;;
  reset) cmd_reset "${1:-long}" ;;
  *)
    usage
    exit 2
    ;;
esac