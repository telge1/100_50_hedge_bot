"""REAL partial TP conditional — preflight before native trigger amend."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_partial_tp_amend_gate_v1 import partial_tp_native_amend_enabled
def partial_tp_amend_preflight(
    *,
    symbol: str,
    session: dict[str, Any],
    line: dict[str, Any],
    live_line_ref: str,
    new_trigger_raw: Decimal,
    short_qty: Decimal | None = None,
) -> dict[str, Any]:
    if not partial_tp_native_amend_enabled():
        return {
            "ok": False,
            "blocked": True,
            "reason": "real_partial_tp_amend_blocked_no_safe_path",
        }
    sym = symbol.upper()
    if session.get("entry_cancel_inflight") or session.get("entry_amend_inflight"):
        return {"ok": False, "blocked": True, "reason": "entry_coordination_inflight"}
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    mapped = (session.get("order_map") or {}).get(live_line_ref) or {}
    oid = str(mapped.get("order_id") or "").strip()
    if not oid:
        return {"ok": False, "blocked": True,
                "reason": "partial_tp_order_unresolved"}
    if (
        mapped.get("hedge_action") != "hedge_close_25"
        and mapped.get("chart_kind") != "hedge_close_25_real"
    ):
        return {"ok": False, "blocked": True,
                "reason": "partial_tp_identity_mismatch"}
    status = str(
        mapped.get("exchange_status")
        or mapped.get("order_status")
        or ""
    ).upper()
    if status in (
        "FILLED", "CANCELLED", "CANCELED",
        "REJECTED", "DEACTIVATED",
        "PARTIALLYFILLEDCANCELED",
    ):
        return {"ok": False, "blocked": True,
                "reason": "partial_tp_not_amendable"}
    if oid == str(lc.get("tp_order_id") or ""):
        tp_state = str(lc.get("tp_state") or "")
        if tp_state in ("TP_FILLED", "TP_REJECTED", "TP_UNKNOWN"):
            return {"ok": False, "blocked": True,
                    "reason": "partial_tp_not_amendable",
                    "tp_state": tp_state}
        if not lc.get("tp_ack") and tp_state not in (
            "TP_ACTIVE", "TP_SUBMITTING"
        ):
            return {"ok": False, "blocked": True,
                    "reason": "partial_tp_not_active"}
    sq = short_qty
    if sq is None:
        try:
            sq = Decimal(str(
                mapped.get("partial_tp_qty") or "0"
            ))
        except Exception:
            sq = Decimal("0")
    if sq is not None and sq <= 0:
        return {"ok": False, "blocked": True, "reason": "no_short_position_for_partial_tp"}
    direction = str(line.get("trigger_direction") or "up")
    try:
        px = round_trade_price(sym, new_trigger_raw)
    except Exception:
        return {"ok": False, "blocked": True, "reason": "invalid_trigger_price"}
    old = mapped.get("confirmed_trigger_price") or line.get("trigger_price_exchange")
    return {
        "ok": True,
        "symbol": sym,
        "live_line_ref": live_line_ref,
        "new_trigger_exchange": format(px, "f"),
        "old_trigger_exchange": str(old) if old is not None else None,
        "mapped_order_id": oid,
        "mapped_order_link_id": mapped.get("order_link_id"),
        "partial_tp_qty": mapped.get("partial_tp_qty"),
    }


def confirmed_partial_tp_trigger_revert(
    session: dict[str, Any], line: dict[str, Any], live_line_ref: str
) -> str | None:
    mapped = (session.get("order_map") or {}).get(live_line_ref) or {}
    for src in (
        mapped.get("confirmed_trigger_price"),
        line.get("exchange_trigger_price"),
        line.get("trigger_price_exchange"),
    ):
        if src not in (None, ""):
            return str(src)
    return None