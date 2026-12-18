"""REAL hedge stop-market chart drag — same release contract as Long Limit amend (adapter: cancel/replace)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_price_snapshot_v1 import fetch_live_price_snapshot
from .hlm_live_trigger_guard_v1 import trigger_block_for_last_price


def hedge_stop_amend_preflight(
    *,
    symbol: str,
    session: dict[str, Any],
    line: dict[str, Any],
    live_line_ref: str,
    new_trigger_raw: Decimal,
) -> dict[str, Any]:
    sym = symbol.upper()
    if session.get("entry_cancel_inflight") or session.get("entry_amend_inflight"):
        return {"ok": False, "blocked": True, "reason": "entry_coordination_inflight"}
    mapped = (session.get("order_map") or {}).get(live_line_ref) or {}
    if not mapped.get("order_id") and not mapped.get("order_link_id"):
        return {"ok": False, "blocked": True, "reason": "no_mapped_hedge_order"}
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
    old = line.get("trigger_price_exchange") or mapped.get("confirmed_trigger_price")
    return {
        "ok": True,
        "symbol": sym,
        "live_line_ref": live_line_ref,
        "new_trigger_exchange": format(px, "f"),
        "old_trigger_exchange": str(old) if old is not None else None,
        "mapped_order_id": mapped.get("order_id"),
        "mapped_order_link_id": mapped.get("order_link_id"),
    }


def confirmed_hedge_trigger_revert(session: dict[str, Any], line: dict[str, Any], live_line_ref: str) -> str | None:
    mapped = (session.get("order_map") or {}).get(live_line_ref) or {}
    for src in (mapped.get("confirmed_trigger_price"), line.get("exchange_trigger_price"), line.get("trigger_price_exchange")):
        if src not in (None, ""):
            return str(src)
    return None