#!/usr/bin/env python3
"""Read-only deploy flat preflight snapshot (exchange + worker + session disk)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
_DASH = _REPO / "dashboard"
for p in (_REPO, _DASH):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

# Legacy CLI defaults when run from the V2 tools worktree against local dashboard paths.
SYMBOL = "DOGEUSDT"
SETUP = "hlm-dogeusdt-baee881d-live"


def _ensure_runtime_sys_path(runtime_root: Path) -> Path:
    dash = runtime_root / "dashboard"
    for p in (runtime_root.resolve(), dash.resolve()):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    return dash


def _long_short(pos_bundle: dict | None) -> tuple[str, str, bool]:
    if not isinstance(pos_bundle, dict) or not pos_bundle.get("ok"):
        return "0", "0", False
    long_s, short_s = Decimal("0"), Decimal("0")
    for row in pos_bundle.get("long") or []:
        long_s += Decimal(str(row.get("size") or row.get("qty") or 0))
    for row in pos_bundle.get("short") or []:
        short_s += Decimal(str(row.get("size") or row.get("qty") or 0))
    return str(long_s), str(short_s), True


def _order_count(orders: dict | None) -> tuple[int, bool]:
    if not isinstance(orders, dict) or not orders.get("ok"):
        return -1, False
    return len(orders.get("orders") or []), True


def _exchange_symbol_scope(*, exec_dir: Path) -> tuple[set[str], list[str]]:
    """Authoritative production safety symbols: registry + owned REAL session files."""
    from research_charts.hlm_autonomous_session_scan_v1 import iter_owned_real_sessions
    from research_charts.hlm_setup_registry_v1 import registry_snapshot

    errors: list[str] = []
    symbols: set[str] = set()
    try:
        reg = registry_snapshot().get("symbol_setups") or {}
        if isinstance(reg, dict):
            symbols |= {str(k).strip().upper() for k in reg if k}
    except Exception as exc:
        errors.append(f"registry_read_failed:{type(exc).__name__}")
    for sym, _sid, _doc in iter_owned_real_sessions(root=exec_dir):
        symbols.add(str(sym).strip().upper())
    if not symbols:
        errors.append("safety_exchange_symbol_scope_empty")
    return symbols, errors


def build_deploy_flat_snapshot(
    runtime_root: Path,
    *,
    exec_root: Path | None = None,
) -> dict[str, Any]:
    """Authoritative operational snapshot for deploy preflight (strict ``preflight_ok`` semantics)."""
    runtime_root = runtime_root.resolve()
    dash = _ensure_runtime_sys_path(runtime_root)
    user_data = dash / "research_charts" / "user_data"

    from research_charts.hlm_autonomous_session_scan_v1 import count_owned_sessions, iter_owned_real_sessions
    from research_charts.hlm_bybit_readonly_v1 import fetch_open_orders, fetch_positions, private_read_status
    from research_charts.hlm_live_pending_entry_v1 import pending_entry_session_active
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    exec_dir = exec_root if exec_root is not None else resolve_real_exec_dir(default_parent=user_data)

    worker_path = dash / "research_charts/user_data/hlm_worker/status.json"
    worker: dict[str, Any] = {}
    worker_status_ok = False
    if worker_path.is_file():
        try:
            worker = json.loads(worker_path.read_text(encoding="utf-8"))
            worker_status_ok = isinstance(worker, dict)
        except (json.JSONDecodeError, OSError):
            worker_status_ok = False
    ws = worker.get("ws") or {} if worker_status_ok else {}
    auto = worker.get("autonomous_worker") or {} if worker_status_ok else {}

    scope_errors: list[str] = []
    symbols, sym_errors = _exchange_symbol_scope(exec_dir=exec_dir)
    scope_errors.extend(sym_errors)

    owned_sessions: list[dict[str, Any]] = []
    unknown_reconciliation_sessions: list[str] = []
    real_session_active_disk = False
    pending_entry_session_active_flag = False
    for sym, sid, doc in iter_owned_real_sessions(root=exec_dir):
        owned_sessions.append({"symbol": sym, "live_setup_id": sid})
        if doc.get("real_session_active"):
            real_session_active_disk = True
        if pending_entry_session_active(doc):
            pending_entry_session_active_flag = True
        if str(doc.get("flat_reconcile_status") or "").upper() == "UNKNOWN":
            unknown_reconciliation_sessions.append(f"{sym}:{sid}")

    session_counts = count_owned_sessions(root=exec_dir)

    exchange_detail: dict[str, Any] = {}
    position_reads_ok = bool(symbols) and not sym_errors
    order_reads_ok = bool(symbols) and not sym_errors
    aggregate_long = Decimal("0")
    aggregate_short = Decimal("0")
    aggregate_orders = 0
    for sym in sorted(symbols):
        positions = fetch_positions(sym)
        long_s, short_s, pos_ok = _long_short(positions if isinstance(positions, dict) else None)
        orders = fetch_open_orders(sym)
        oc, ord_ok = _order_count(orders if isinstance(orders, dict) else None)
        position_reads_ok = position_reads_ok and pos_ok
        order_reads_ok = order_reads_ok and ord_ok
        aggregate_long += Decimal(long_s)
        aggregate_short += Decimal(short_s)
        if oc >= 0:
            aggregate_orders += oc
        exchange_detail[sym] = {
            "long_size": long_s,
            "short_size": short_s,
            "open_orders_count": oc,
            "position_read_ok": pos_ok,
            "order_read_ok": ord_ok,
        }

    last_execution_fault = worker.get("last_execution_fault") if worker_status_ok else None
    fault_present = last_execution_fault not in (None, "")

    gates = {
        "worker_status_ok": worker_status_ok,
        "worker_online": bool(worker.get("worker_online")) if worker_status_ok else False,
        "ws_connected": bool(ws.get("connected")) if worker_status_ok else False,
        "ws_authenticated": bool(ws.get("authenticated")) if worker_status_ok else False,
        "autonomous_observe_only": auto.get("observe_only") is True if worker_status_ok else False,
        "position_reads_ok": position_reads_ok,
        "order_reads_ok": order_reads_ok,
        "exchange_flat": aggregate_long == 0 and aggregate_short == 0 and aggregate_orders == 0,
        "no_real_session_active_disk": not real_session_active_disk,
        "no_pending_entry": not pending_entry_session_active_flag,
        "no_unknown_reconciliation": len(unknown_reconciliation_sessions) == 0,
        "no_owned_active_sessions": session_counts.get("active_sessions", 0) == 0,
        "no_owned_pending_sessions": session_counts.get("pending_sessions", 0) == 0,
        "no_execution_fault": not fault_present,
        "safety_symbol_scope_ok": bool(symbols) and not sym_errors,
    }

    preflight_ok = all(gates.values())

    gates_disarmed = dict(gates)
    gates_disarmed["no_execution_fault"] = True
    preflight_ok_disarmed = all(gates_disarmed.values())

    private_read: dict[str, Any] = {}
    try:
        private_read = private_read_status()
    except Exception as exc:
        private_read = {"ok": False, "error": type(exc).__name__}

    return {
        "runtime_root": str(runtime_root),
        "exec_dir": str(exec_dir),
        "symbols_checked": sorted(symbols),
        "scope_errors": scope_errors,
        "long_size": str(aggregate_long),
        "short_size": str(aggregate_short),
        "open_orders_count": aggregate_orders,
        "exchange_by_symbol": exchange_detail,
        "real_session_active_disk": real_session_active_disk,
        "pending_entry_session_active": pending_entry_session_active_flag,
        "unknown_reconciliation_sessions": unknown_reconciliation_sessions,
        "owned_session_counts": session_counts,
        "owned_sessions": owned_sessions,
        "private_read": private_read,
        "worker": {
            "worker_online": worker.get("worker_online"),
            "connected": ws.get("connected"),
            "authenticated": ws.get("authenticated"),
            "active_sessions": worker.get("active_sessions"),
            "last_execution_fault": last_execution_fault,
            "autonomous_observe_only": auto.get("observe_only"),
        },
        "gates": gates,
        "preflight_ok": preflight_ok,
        "preflight_ok_disarmed": preflight_ok_disarmed,
        "actual_exchange_writes": 0,
        # Legacy fields preserved for existing consumers:
        "symbol": SYMBOL,
    }


def blockers_from_snapshot_for_disarmed_deploy(snapshot: dict[str, Any]) -> list[str]:
    """Map failed snapshot gates to deploy blockers; allow sole historical execution fault."""
    if snapshot.get("scope_errors"):
        return [f"OPERATIONAL_SAFETY_SCOPE_ERROR:{e}" for e in snapshot["scope_errors"]]
    if snapshot.get("preflight_ok_disarmed"):
        return []

    gates: dict[str, bool] = snapshot.get("gates") or {}
    mapping = {
        "worker_status_ok": "OPERATIONAL_WORKER_STATUS_UNREADABLE",
        "worker_online": "OPERATIONAL_WORKER_OFFLINE",
        "ws_connected": "OPERATIONAL_WS_NOT_CONNECTED",
        "ws_authenticated": "OPERATIONAL_WS_NOT_AUTHENTICATED",
        "autonomous_observe_only": "OPERATIONAL_AUTONOMOUS_NOT_OBSERVE_ONLY",
        "safety_symbol_scope_ok": "OPERATIONAL_SAFETY_SYMBOL_SCOPE_UNDEFINED",
        "position_reads_ok": "OPERATIONAL_POSITION_READ_FAILED",
        "order_reads_ok": "OPERATIONAL_ORDER_READ_FAILED",
        "exchange_flat": "OPERATIONAL_EXCHANGE_NOT_FLAT",
        "no_real_session_active_disk": "OPERATIONAL_REAL_SESSION_ACTIVE",
        "no_pending_entry": "OPERATIONAL_PENDING_ENTRY_ACTIVE",
        "no_unknown_reconciliation": "OPERATIONAL_UNKNOWN_RECONCILIATION_SESSION",
        "no_owned_active_sessions": "OPERATIONAL_OWNED_ACTIVE_SESSIONS_PRESENT",
        "no_owned_pending_sessions": "OPERATIONAL_OWNED_PENDING_SESSIONS_PRESENT",
    }
    blockers: list[str] = []
    for gate, blocker in mapping.items():
        if gate == "no_execution_fault":
            continue
        if not gates.get(gate, False):
            blockers.append(blocker)
    if not blockers:
        blockers.append("OPERATIONAL_SNAPSHOT_PREFLIGHT_FAILED")
    return blockers


def _parse_proc_environ(data: bytes) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in data.split(b"\0"):
        if b"=" not in part:
            continue
        k, v = part.split(b"=", 1)
        try:
            out[k.decode("utf-8")] = v.decode("utf-8")
        except UnicodeDecodeError:
            continue
    return out


def read_dashboard_service_mainpid_environ() -> tuple[int | None, dict[str, str], list[str]]:
    """Resolve dashboard.service MainPID, :3000 listener ownership, and process environ."""
    import re
    import subprocess

    errors: list[str] = []
    proc = subprocess.run(
        ["systemctl", "--user", "show", "dashboard.service", "-p", "MainPID", "--value"],
        capture_output=True,
        text=True,
        check=False,
    )
    raw_pid = (proc.stdout or "").strip()
    if proc.returncode != 0 or not raw_pid or raw_pid == "0":
        return None, {}, ["OPERATIONAL_DASHBOARD_MAINPID_MISSING"]
    try:
        mainpid = int(raw_pid)
    except ValueError:
        return None, {}, ["OPERATIONAL_DASHBOARD_MAINPID_INVALID"]

    listener_pid: int | None = None
    ss = subprocess.run(["ss", "-ltnp"], capture_output=True, text=True, check=False)
    if ss.returncode == 0:
        for line in (ss.stdout or "").splitlines():
            if ":3000" not in line:
                continue
            m = re.search(r"pid=(\d+)", line)
            if m:
                listener_pid = int(m.group(1))
                break
    if listener_pid is None:
        errors.append("OPERATIONAL_DASHBOARD_LISTENER_MISSING")
    elif listener_pid != mainpid:
        errors.append("OPERATIONAL_DASHBOARD_MAINPID_LISTENER_MISMATCH")

    env_path = Path(f"/proc/{mainpid}/environ")
    if not env_path.is_file():
        errors.append("OPERATIONAL_DASHBOARD_ENV_UNREADABLE")
        return mainpid, {}, errors
    try:
        env = _parse_proc_environ(env_path.read_bytes())
    except OSError:
        errors.append("OPERATIONAL_DASHBOARD_ENV_UNREADABLE")
        return mainpid, {}, errors
    return mainpid, env, errors


def evaluate_disarmed_operational_safety(
    runtime_root: Path,
    *,
    require_mainpid_env: bool = True,
) -> tuple[bool, list[str], dict]:
    """DISARMED chart-only gate using authoritative flat snapshot + running dashboard process."""
    blockers: list[str] = []
    detail: dict[str, Any] = {}

    if os.environ.get("HLM_PRIVATE_READ_ENABLED") not in ("1", "true", "TRUE", "yes", "YES"):
        blockers.append("OPERATIONAL_PRIVATE_READ_NOT_ENABLED")
        return False, blockers, detail

    exec_root: Path | None = None
    if require_mainpid_env:
        _mainpid, proc_env, proc_errors = read_dashboard_service_mainpid_environ()
        blockers.extend(proc_errors)
        writes = proc_env.get("HLM_LIVE_REAL_WRITES")
        armed = proc_env.get("HLM_LIVE_USER_REAL_ARMED")
        detail["dashboard_mainpid_env"] = {
            "HLM_LIVE_REAL_WRITES": writes,
            "HLM_LIVE_USER_REAL_ARMED": armed,
        }
        if writes != "0":
            blockers.append("OPERATIONAL_DASHBOARD_REAL_WRITES_NOT_DISABLED")
        if armed != "0":
            blockers.append("OPERATIONAL_DASHBOARD_REAL_ARMED_NOT_DISABLED")
        exec_data = proc_env.get("HLM_LIVE_REAL_EXEC_DATA_DIR")
        if exec_data:
            exec_root = Path(exec_data)

    try:
        snapshot = build_deploy_flat_snapshot(runtime_root, exec_root=exec_root)
    except Exception as exc:
        blockers.append(f"OPERATIONAL_SNAPSHOT_BUILD_FAILED:{type(exc).__name__}")
        return False, blockers, detail

    detail["operational_snapshot"] = {
        "preflight_ok": snapshot.get("preflight_ok"),
        "preflight_ok_disarmed": snapshot.get("preflight_ok_disarmed"),
        "symbols_checked": snapshot.get("symbols_checked"),
        "last_execution_fault": (snapshot.get("worker") or {}).get("last_execution_fault"),
    }
    blockers.extend(blockers_from_snapshot_for_disarmed_deploy(snapshot))
    ok = len(blockers) == 0
    return ok, blockers, detail


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runtime-root",
        type=Path,
        default=_REPO,
        help="Production or dev runtime repo root (parent of dashboard/)",
    )
    parser.add_argument("--exec-root", type=Path, default=None, help="Optional REAL exec data directory override")
    args = parser.parse_args()
    out = build_deploy_flat_snapshot(args.runtime_root.resolve(), exec_root=args.exec_root)
    dest = os.environ.get("HLM_DEPLOY_PREFLIGHT_OUT", "")
    payload = json.dumps(out, indent=2)
    if dest:
        Path(dest).write_text(payload, encoding="utf-8")
    else:
        print(payload)
    return 0 if out.get("preflight_ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())