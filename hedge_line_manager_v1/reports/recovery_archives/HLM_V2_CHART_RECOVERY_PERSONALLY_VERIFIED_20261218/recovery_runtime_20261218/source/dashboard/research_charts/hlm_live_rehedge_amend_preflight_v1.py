"""REAL Re-Hedge — native trigger price amend preflight."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_price_snapshot_v1 import fetch_live_price_snapshot
from .hlm_live_rehedge_gate_v1 import rehedge_native_amend_enabled
from .hlm_live_rehedge_validation_v1 import find_rehedge_preview_line
from .hlm_live_trigger_guard_v1 import trigger_block_for_last_price


def rehedge_amend_preflight(
    *,
    symbol: str,
    session: dict[str, Any],
    line: dict[str, Any],
    live_line_ref: str,
    new_trigger_raw: Decimal,
) -> dict[str, Any]:
    if not rehedge_native_amend_enabled():
        return {"ok": False, "blocked": True, "reason": "real_rehedge_amend_blocked_no_safe_path"}
    if session.get("rehedge_qty_amend_locked"):
        return {"ok": False, "blocked": True, "reason": "rehedge_qty_amend_inflight"}
    sym = symbol.upper()
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    if str(lc.get("rehedge_state") or "") in ("REHEDGE_UNKNOWN", "REHEDGE_REJECTED"):
        return {"ok": False, "blocked": True, "reason": "rehedge_not_amendable"}
    ref = live_line_ref or str(line.get("live_line_ref") or "")
    mapped = (session.get("order_map") or {}).get(ref) or {}
    oid = str(mapped.get("order_id") or lc.get("rehedge_order_id") or "").strip()
    if not oid:
        return {"ok": False, "blocked": True, "reason": "rehedge_order_unresolved"}
    direction = str(line.get("trigger_direction") or "down")
    try:
        px = round_trade_price(sym, new_trigger_raw)
    except Exception:
        return {"ok": False, "blocked": True, "reason": "invalid_trigger_price"}
    prices = fetch_live_price_snapshot(sym)
    block = trigger_block_for_last_price(
        trigger_price=px,
        trigger_direction=direction,
        trigger_by="LastPrice",
        prices=prices,
    )
    if block:
        return {"ok": False, **block}
    return {
        "ok": True,
        "symbol": sym,
        "live_line_ref": ref,
        "new_trigger_exchange": format(px, "f"),
        "mapped_order_id": oid,
        "mapped_order_link_id": mapped.get("order_link_id"),
        "rehedge_qty": mapped.get("rehedge_qty") or lc.get("rehedge_submitted_qty"),
    }


def confirmed_rehedge_trigger_revert(session: dict[str, Any], line: dict[str, Any], live_line_ref: str) -> str | None:
    mapped = (session.get("order_map") or {}).get(live_line_ref) or {}
    val = mapped.get("confirmed_trigger_price") or line.get("trigger_price_exchange")
    return str(val) if val is not None else None