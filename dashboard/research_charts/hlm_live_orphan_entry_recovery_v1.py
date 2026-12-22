"""Controlled recovery for orphan local live-entry mappings (no exchange cancel fiction)."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_entry_dedup_v1 import is_orphan_local_entry_mapping, matching_setup_open_orders
from .hlm_live_real_audit_v1 import append_audit_event
from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir, save_real_session
from .hlm_order_ownership_v1 import filter_setup_orders


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _file_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def prefetch_exchange_snapshot(symbol: str, setup_id: str, session: dict[str, Any]) -> dict[str, Any]:
    from hlm.exchange.bybit.rest.independent_read_pair import run_independent_read_pair

    from .hlm_bybit_readonly_v1 import fetch_open_orders, fetch_positions

    sym = symbol.upper()
    pos, oo = run_independent_read_pair(
        lambda: fetch_positions(sym),
        lambda: fetch_open_orders(sym),
    )
    orders = list(oo.get("orders") or [])
    setup_orders = filter_setup_orders(orders, setup_id.replace("-live", ""))
    entry_row = (session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    matched = matching_setup_open_orders(orders, setup_id=setup_id, entry_row=entry_row)
    long_sz = sum(float(r.get("size") or 0) for r in pos.get("long") or [])
    short_sz = sum(float(r.get("size") or 0) for r in pos.get("short") or [])
    pos_ok = bool(pos.get("ok", True))
    oo_ok = bool(oo.get("ok", True))
    return {
        "ok": pos_ok and oo_ok,
        "long_qty": long_sz if pos_ok else None,
        "short_qty": short_sz if pos_ok else None,
        "open_orders_total": len(orders) if oo_ok else None,
        "setup_open_orders": len(setup_orders) if oo_ok else None,
        "entry_open_matches": len(matched) if oo_ok else None,
        "setup_order_links": [str(o.get("orderLinkId") or "") for o in setup_orders],
        "order_writes_disabled": True,
        "positions_ok": pos_ok,
        "open_orders_ok": oo_ok,
        "positions_bundle": pos,
        "open_orders_bundle": oo,
    }


def recover_orphan_live_entry_mapping(
    *,
    symbol: str,
    live_setup_id: str,
    operator: str,
    reason: str,
    exchange_snapshot: dict[str, Any] | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Remove orphan live-entry from order_map when exchange confirms no entry order."""
    sym = symbol.upper()
    root = root or resolve_real_exec_dir()
    session = load_real_session(sym, live_setup_id, root=root) or {}
    if not is_orphan_local_entry_mapping(session):
        return {
            "ok": False,
            "blocked": True,
            "reason": "not_orphan_local_entry",
            "actual_exchange_writes": 0,
        }

    snap = exchange_snapshot or prefetch_exchange_snapshot(sym, live_setup_id, session)
    if int(snap.get("entry_open_matches") or 0) > 0:
        return {
            "ok": False,
            "blocked": True,
            "reason": "exchange_entry_order_still_open",
            "exchange_snapshot": snap,
            "actual_exchange_writes": 0,
        }

    path = root / f"{sym}_{live_setup_id.replace('/', '_')}_real_exec.json"
    backup_dir = root / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / f"pre_p1gd_orphan_entry_{path.name}.{_file_stamp()}"
    if path.is_file():
        shutil.copy2(path, backup_path)

    prior_map = dict(session.get("order_map") or {})
    removed = dict(prior_map.get(LIVE_ENTRY_REF) or {})
    new_map = dict(prior_map)
    new_map.pop(LIVE_ENTRY_REF, None)

    session["order_map"] = new_map
    session["orphan_entry_recovered_at"] = _utc_stamp()
    session["orphan_entry_recovered_by"] = operator
    session["recovered_entry_mapping"] = removed
    session["pending_entry_session_active"] = False
    if not session.get("real_session_active"):
        session.pop("entry_submit_inflight", None)

    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(session, indent=2), encoding="utf-8")
    os.replace(tmp, path)

    append_audit_event(
        symbol=sym,
        live_setup_id=live_setup_id,
        event_type="orphan_entry_mapping_recovered",
        payload={
            "operator": operator,
            "reason": reason,
            "removed_mapping": removed,
            "exchange_snapshot": snap,
            "backup_path": str(backup_path),
        },
        root=None,
    )

    # Release symbol guard only when no HLM session ownership remains
    if not session.get("real_session_active") and not session.get("pending_entry_session_active"):
        try:
            from fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1 import write_guard_symbol

            write_guard_symbol(symbol=sym, setup_id=live_setup_id.replace("-live", ""), live_armed=False)
        except Exception:
            pass

    return {
        "ok": True,
        "symbol": sym,
        "live_setup_id": live_setup_id,
        "removed_mapping": removed,
        "backup_path": str(backup_path),
        "exchange_snapshot": snap,
        "actual_exchange_writes": 0,
    }