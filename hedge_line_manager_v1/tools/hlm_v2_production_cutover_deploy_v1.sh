#!/usr/bin/env bash
# HLM V2 — deterministic fail-closed production cutover (Master Operating Protocol V2 §11).
# Operator-only. Review before execution; do not run without PM authorization.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
V2_WORKTREE="${HLM_V2_WORKTREE:-/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev}"
PROD_ROOT="${HLM_PRODUCTION_ROOT:-/home/telgenbuescher/projects/spread_recovery_hedge_short_dev}"
POOLS_ROOT="${POOLS_OB_DELTA_BOT_ROOT:-/home/telgenbuescher/projects/pools+ob+delta_bot}"
SYMBOL="${HLM_CUTOVER_SYMBOL:-DOGEUSDT}"
HEALTH_URL="${HLM_CUTOVER_HEALTH_URL:-http://127.0.0.1:3000/api/health}"
HEALTH_DEADLINE_SEC="${HLM_CUTOVER_HEALTH_DEADLINE_SEC:-15}"

PATCH_ARCHIVE="${HLM_PRODUCTION_RECOVERY_PATCH:-/home/telgenbuescher/.local/state/cursor/agent-stores/cursor_agent_stores/23a5a049-776e-48fe-aacc-6523b42de2bd/files/production_recovery_snapshot_20261215/production_uncommitted.patch}"

REAL_EXEC_DIR="${PROD_ROOT}/dashboard/research_charts/user_data/hlm_live_real_exec_v1"
SESSION_BACKUP_ROOT="${PROD_ROOT}/backups/pre_v2_cutover"
DEPLOY_MANIFEST_DIR="${SESSION_BACKUP_ROOT}/manifests"
DROP_IN_DIR="${HOME}/.config/systemd/user/dashboard.service.d"
DROP_IN_FILE="${DROP_IN_DIR}/zz-hlm-v2-modular-runtime.conf"

log() { printf '[hlm_v2_cutover] %s\n' "$*" >&2; }
die() { log "FATAL: $*"; exit 1; }

require_path() {
  [[ -e "$1" ]] || die "missing required path: $1"
}

step_live_flat_check() {
  log "Step 1/7 — read-only exchange flat check (${SYMBOL})"
  export POOLS_OB_DELTA_BOT_ROOT="$POOLS_ROOT"
  export HLM_PRIVATE_READ_ENABLED=1
  export PYTHONPATH="${PROD_ROOT}/src:${PROD_ROOT}:${PROD_ROOT}/dashboard:${POOLS_ROOT}:${POOLS_ROOT}/backtester/short${PYTHONPATH:+:${PYTHONPATH}}"
  python3 - <<'PY' "$SYMBOL"
import json
import os
import sys
from decimal import Decimal

sym = sys.argv[1].upper()
os.environ.setdefault("HLM_PRIVATE_READ_ENABLED", "1")
from research_charts.hlm_bybit_readonly_v1 import fetch_open_orders, fetch_positions

def _size(rows: list) -> Decimal:
    total = Decimal("0")
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        total += Decimal(str(row.get("size") or "0"))
    return total

pos = fetch_positions(sym)
if not pos.get("ok", True) and pos.get("retCode") not in (None, 0):
    print(json.dumps({"ok": False, "reason": "positions_read_failed", "detail": pos}))
    sys.exit(2)
long_rows = pos.get("long") if isinstance(pos.get("long"), list) else (pos.get("positions") or {}).get("long")
short_rows = pos.get("short") if isinstance(pos.get("short"), list) else (pos.get("positions") or {}).get("short")
long_qty = _size(long_rows or [])
short_qty = _size(short_rows or [])
orders = fetch_open_orders(sym)
order_list = orders.get("orders") if isinstance(orders, dict) else orders
open_count = len(order_list or [])
out = {
    "ok": long_qty == 0 and short_qty == 0 and open_count == 0,
    "symbol": sym,
    "long_qty": format(long_qty, "f"),
    "short_qty": format(short_qty, "f"),
    "open_orders": open_count,
}
print(json.dumps(out))
if not out["ok"]:
    sys.exit(3)
PY
}

step_backup_verification() {
  log "Step 2/7 — pre-cutover backup patch verification"
  require_path "$PATCH_ARCHIVE"
  local expected="1a6a2a2c891a1295aca9a73c3ee01c6029ad4b8f9eb4ae00d625a7dde864926c"
  local actual
  actual="$(sha256sum "$PATCH_ARCHIVE" | awk '{print $1}')"
  [[ "$actual" == "$expected" ]] || die "patch SHA256 mismatch (expected ${expected}, got ${actual})"
  log "patch archive OK (${actual})"
}

step_stop_dashboard() {
  log "Step 3/7 — graceful dashboard stop"
  systemctl --user stop dashboard.service || true
  local state
  state="$(systemctl --user is-active dashboard.service 2>/dev/null || true)"
  case "$state" in
    inactive|failed|"")
      log "dashboard.service stopped (state=${state:-unknown})"
      ;;
    *)
      die "dashboard.service still active after stop (state=${state})"
      ;;
  esac
  if ss -ltnp 2>/dev/null | grep -q ':3000'; then
    die "listener still bound on :3000 after stop"
  fi
}

step_archive_active_sessions() {
  log "Step 4/7 — archive historical REAL sessions (real_session_active=true)"
  local stamp dest
  stamp="$(date -u +%Y%m%dT%H%M%SZ)"
  dest="${SESSION_BACKUP_ROOT}/${stamp}/hlm_live_real_exec_v1"
  mkdir -p "$dest"
  if [[ ! -d "$REAL_EXEC_DIR" ]]; then
    log "no real exec dir (${REAL_EXEC_DIR}); skip archival"
    return 0
  fi
  python3 - <<'PY' "$REAL_EXEC_DIR" "$dest"
import json
import shutil
import sys
from pathlib import Path

src = Path(sys.argv[1])
dest = Path(sys.argv[2])
moved = 0
for path in sorted(src.rglob("*.json")):
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        continue
    if doc.get("real_session_active") is True:
        target = dest / path.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(target))
        moved += 1
print(json.dumps({"moved": moved, "dest": str(dest)}))
PY
}

step_deploy_v2_packages() {
  log "Step 5/7 — deploy V2 src/hlm, research_charts, order_engine"
  require_path "${V2_WORKTREE}/src/hlm"
  require_path "${V2_WORKTREE}/dashboard/research_charts"
  mkdir -p "${PROD_ROOT}/src" "${PROD_ROOT}/dashboard"
  rsync -a --checksum "${V2_WORKTREE}/src/hlm/" "${PROD_ROOT}/src/hlm/"
  rsync -a --checksum "${V2_WORKTREE}/dashboard/research_charts/" "${PROD_ROOT}/dashboard/research_charts/"
  rsync -a --checksum "${V2_WORKTREE}/dashboard/static/" "${PROD_ROOT}/dashboard/static/"
  rsync -a --checksum "${V2_WORKTREE}/dashboard/templates/" "${PROD_ROOT}/dashboard/templates/"
  if [[ -d "${V2_WORKTREE}/order_engine" ]]; then
    if [[ ! -d "${PROD_ROOT}/order_engine" ]]; then
      rsync -a --checksum "${V2_WORKTREE}/order_engine/" "${PROD_ROOT}/order_engine/"
      log "order_engine copied (was missing)"
    else
      log "order_engine already present — not overwriting"
    fi
  fi
  mkdir -p "$DEPLOY_MANIFEST_DIR"
  local manifest="${DEPLOY_MANIFEST_DIR}/hlm_v2_cutover_deploy_${SYMBOL}_$(date -u +%Y%m%dT%H%M%SZ).sha256"
  (
    cd "$PROD_ROOT"
    find src/hlm dashboard/research_charts dashboard/static dashboard/templates \
      -path "*/__pycache__*" -prune -o \
      -path "*/user_data*" -prune -o \
      -type f -print0 | sort -z | xargs -0 sha256sum
  ) >"$manifest"
  log "deploy manifest: ${manifest}"
}

step_write_systemd_dropin() {
  log "Step 6/7 — write systemd drop-in (${DROP_IN_FILE})"
  mkdir -p "$DROP_IN_DIR"
  cat >"$DROP_IN_FILE" <<'EOF'
[Service]
Environment=PYTHONPATH=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/src:/home/telgenbuescher/projects/spread_recovery_hedge_short_dev:/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard:/home/telgenbuescher/projects/pools+ob+delta_bot:/home/telgenbuescher/projects/pools+ob+delta_bot/backtester/short
Environment=HLM_TRADE_COORDINATOR_ENFORCEMENT=1
Environment=HLM_V2_BYBIT_REST_PORT=1
Environment=HLM_LIVE_REAL_WRITES=0
Environment=HLM_LIVE_USER_REAL_ARMED=0
Environment=HLM_AUTONOMOUS_OBSERVE_ONLY=1
Environment=HLM_LIVE_REAL_EXEC_DATA_DIR=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/user_data/hlm_live_real_exec_v1
Environment=HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION=1
EOF
}

step_start_and_verify() {
  log "Step 7/7 — daemon-reload, restart, health verification"
  systemctl --user daemon-reload
  systemctl --user restart dashboard.service
  local deadline=$((SECONDS + HEALTH_DEADLINE_SEC))
  local code="000"
  while ((SECONDS < deadline)); do
    code="$(curl -fsS -o /dev/null -w '%{http_code}' "$HEALTH_URL" 2>/dev/null || echo 000)"
    if [[ "$code" == "200" ]]; then
      break
    fi
    sleep 0.5
  done
  [[ "$code" == "200" ]] || die "health check failed (last http=${code})"
  local mainpid listener_pid
  mainpid="$(systemctl --user show dashboard.service -p MainPID --value)"
  [[ -n "$mainpid" && "$mainpid" != "0" ]] || die "MainPID missing after restart"
  listener_pid="$(ss -ltnp 2>/dev/null | awk '/:3000/ {print $0}' | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | head -1)"
  [[ -n "$listener_pid" ]] || die "no listener on :3000"
  [[ "$mainpid" == "$listener_pid" ]] || die "MainPID ${mainpid} != :3000 listener pid ${listener_pid}"
  local env_file="/proc/${mainpid}/environ"
  [[ -r "$env_file" ]] || die "cannot read ${env_file}"
  tr '\0' '\n' <"$env_file" | grep -q '^HLM_LIVE_REAL_WRITES=0$' || die "HLM_LIVE_REAL_WRITES not disarmed"
  tr '\0' '\n' <"$env_file" | grep -q '^HLM_LIVE_USER_REAL_ARMED=0$' || die "HLM_LIVE_USER_REAL_ARMED not disarmed"
  log "cutover complete — health=200 MainPID=${mainpid} REAL disarmed"
}

main() {
  [[ "${HLM_V2_CUTOVER_DEPLOY_AUTHORIZED:-}" == "1" ]] || die "set HLM_V2_CUTOVER_DEPLOY_AUTHORIZED=1 to execute"
  require_path "$PROD_ROOT"
  require_path "$V2_WORKTREE"
  step_live_flat_check
  step_backup_verification
  step_stop_dashboard
  step_archive_active_sessions
  step_deploy_v2_packages
  step_write_systemd_dropin
  step_start_and_verify
}

main "$@"