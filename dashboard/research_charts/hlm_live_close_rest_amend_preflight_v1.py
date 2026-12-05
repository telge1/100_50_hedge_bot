"""REAL Close Rest — native trigger amend preflight (rising trigger)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF, close_rest_native_amend_enabled
from .hlm_live_price_snapshot_v1 import fetch_live_price_snapshot
from .hlm_live_trigger_guard_v1 import trigger_block_for_last_price


def close_rest_amend_preflight(
    *,
    symbol: str,
    session: dict[str, Any],
    line: dict[str, Any],
    live_line_ref: str,
    new_trigger_raw: Decimal,
    short_qty: Decimal | None = None,
) -> dict[str, Any]:
    if not close_rest_native_amend_enabled():
        return {"ok": False, "blocked": True, "reason": "real_close_rest_amend_blocked_no_safe_path"}
    sym = symbol.upper()
    if session.get("entry_cancel_inflight") or session.get("entry_amend_inflight"):
        return {"ok": False, "blocked": True, "reason": "entry_coordination_inflight"}
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    cr_state = str(lc.get("close_rest_state") or "")
    if cr_state in ("CLOSE_REST_FILLED", "CLOSE_REST_REJECTED", "CLOSE_REST_UNKNOWN"):
        return {"ok": False, "blocked": True, "reason": "close_rest_not_amendable", "close_rest_state": cr_state}
    if cr_state not in ("CLOSE_REST_ACTIVE", "CLOSE_REST_SUBMITTING"):
        if not lc.get("close_rest_order_id"):
            return {"ok": False, "blocked": True, "reason": "close_rest_not_active"}
    ref = live_line_ref or CLOSE_REST_AUTO_LINE_REF
    mapped = (session.get("order_map") or {}).get(ref) or {}
    oid = str(mapped.get("order_id") or lc.get("close_rest_order_id") or "").strip()
    if not oid:
        return {"ok": False, "blocked": True, "reason": "close_rest_order_unresolved"}
    sq = short_qty
    if sq is None:
        try:
            sq = Decimal(str(mapped.get("close_rest_qty") or lc.get("close_rest_submitted_qty") or "0"))
        except Exception:
            sq = Decimal("0")
    if sq is not None and sq <= 0:
        return {"ok": False, "blocked": True, "reason": "no_short_for_close_rest"}
    direction = str(line.get("trigger_direction") or "up")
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
    old = mapped.get("confirmed_trigger_price") or line.get("trigger_price_exchange")
    return {
        "ok": True,
        "symbol": sym,
        "live_line_ref": ref,
        "new_trigger_exchange": format(px, "f"),
        "old_trigger_exchange": str(old) if old is not None else None,
        "mapped_order_id": oid,
        "mapped_order_link_id": mapped.get("order_link_id") or lc.get("close_rest_order_link_id"),
        "close_rest_qty": mapped.get("close_rest_qty") or lc.get("close_rest_submitted_qty"),
    }


def confirmed_close_rest_trigger_revert(
    session: dict[str, Any], line: dict[str, Any], live_line_ref: str
) -> str | None:
    ref = live_line_ref or CLOSE_REST_AUTO_LINE_REF
    mapped = (session.get("order_map") or {}).get(ref) or {}
    val = mapped.get("confirmed_trigger_price") or line.get("trigger_price_exchange")
    return str(val) if val is not None else None


def synthetic_close_rest_line(session: dict[str, Any], live_line_ref: str) -> dict[str, Any]:
    ref = live_line_ref or CLOSE_REST_AUTO_LINE_REF
    mapped = (session.get("order_map") or {}).get(ref) or {}
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    trig = mapped.get("confirmed_trigger_price") or lc.get("close_rest_submitted_trigger")
    return {
        "hedge_action": "hedge_close_rest",
        "trigger_direction": "up",
        "trigger_price_exchange": trig,
        "live_line_ref": ref,
    }