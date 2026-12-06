#!/usr/bin/env python3
"""Read-only deploy flat preflight snapshot (exchange + worker + session disk)."""

from __future__ import annotations

import json
import os
import sys
from decimal import Decimal
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_DASH = _REPO / "dashboard"
for p in (_REPO, _DASH):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

SYMBOL = "DOGEUSDT"
SETUP = "hlm-dogeusdt-baee881d-live"


def _long_short(pos_bundle: dict | None) -> tuple[str, str]:
    long_s, short_s = "0", "0"
    if not isinstance(pos_bundle, dict) or not pos_bundle.get("ok"):
        return long_s, short_s
    for row in pos_bundle.get("long") or []:
        try:
            long_s = str(Decimal(str(row.get("size") or row.get("qty") or 0)))
        except Exception:
            pass
    for row in pos_bundle.get("short") or []:
        try:
            short_s = str(Decimal(str(row.get("size") or row.get("qty") or 0)))
        except Exception:
            pass
    return long_s, short_s


def main() -> int:
    from research_charts.hlm_bybit_readonly_v1 import fetch_open_orders, fetch_positions
    from research_charts.hlm_live_pending_entry_v1 import pending_entry_session_active
    from research_charts.hlm_live_real_session_v1 import real_session_active
    from research_charts.hlm_live_real_store_v1 import load_real_session
    from research_charts.hlm_bybit_readonly_v1 import private_read_status

    worker_path = _DASH / "research_charts/user_data/hlm_worker/status.json"
    worker: dict = {}
    if worker_path.is_file():
        worker = json.loads(worker_path.read_text(encoding="utf-8"))
    ws = worker.get("ws") or {}

    doc = load_real_session(SYMBOL, SETUP)
    real_disk = bool(doc and doc.get("real_session_active"))
    pending = pending_entry_session_active(doc) if doc else False

    unknown: list[str] = []
    if doc and str(doc.get("flat_reconcile_status") or "").upper() == "UNKNOWN":
        unknown.append(SETUP)

    positions = fetch_positions(SYMBOL)
    orders = fetch_open_orders(SYMBOL)
    long_s, short_s = _long_short(positions if isinstance(positions, dict) else None)
    order_count = 0
    if isinstance(orders, dict) and orders.get("ok"):
        order_count = len(orders.get("orders") or [])

    preflight_ok = (
        Decimal(long_s) == 0
        and Decimal(short_s) == 0
        and order_count == 0
        and not real_disk
        and not pending
        and not unknown
        and bool(worker.get("worker_online"))
        and bool(ws.get("connected"))
        and bool(ws.get("authenticated"))
        and worker.get("last_execution_fault") in (None, "")
    )

    out = {
        "symbol": SYMBOL,
        "long_size": long_s,
        "short_size": short_s,
        "open_orders_count": order_count,
        "real_session_active_disk": real_disk,
        "pending_entry_session_active": pending,
        "unknown_reconciliation_sessions": unknown,
        "private_read": private_read_status(),
        "worker": {
            "worker_online": worker.get("worker_online"),
            "connected": ws.get("connected"),
            "authenticated": ws.get("authenticated"),
            "active_sessions": worker.get("active_sessions"),
            "last_execution_fault": worker.get("last_execution_fault"),
        },
        "actual_exchange_writes": 0,
        "preflight_ok": preflight_ok,
    }
    dest = os.environ.get("HLM_DEPLOY_PREFLIGHT_OUT", "")
    if dest:
        Path(dest).write_text(json.dumps(out, indent=2), encoding="utf-8")
    else:
        print(json.dumps(out, indent=2))
    return 0 if preflight_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())