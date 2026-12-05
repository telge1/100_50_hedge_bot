"""Bind Re-Hedge conditional order into order_map after create."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_live_partial_tp_bind_v1 import fetch_open_order_rows
from .hlm_live_rehedge_gate_v1 import RE_HEDGE_REAL_KIND


def bind_rehedge_after_create(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    live_line_ref: str,
    line: dict[str, Any],
    expected_qty: Decimal,
    expected_trigger: Decimal,
    executor: Any | None,
    symbol: str,
    open_orders_before: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    before = list(open_orders_before or [])
    if not before and executor is not None:
        before = fetch_open_order_rows(executor, symbol=sym)
    after = fetch_open_order_rows(executor, symbol=sym) if executor is not None else []
    resolved = _resolve_new_rehedge_order(
        symbol=sym,
        open_orders_before=before,
        open_orders_after=after,
        expected_qty=expected_qty,
        expected_trigger=expected_trigger,
        order_link_id=str((line or {}).get("order_link_id") or ""),
    )
    if not resolved.get("ok"):
        lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
        lc.setdefault("blockers", []).append(str(resolved.get("reason") or "rehedge_order_unresolved"))
        session_doc["hedge_lifecycle_p1hfg"] = lc
        return {**resolved, "bound": False}

    gen = int(session_doc.get("entry_order_link_generation") or 1)
    oid = str(resolved["order_id"])
    omap = dict(session_doc.get("order_map") or {})
    omap[live_line_ref] = {
        "order_id": oid,
        "order_link_id": resolved.get("order_link_id"),
        "confirmed_trigger_price": resolved.get("trigger_price"),
        "hedge_action": "re_hedge_50",
        "drawing_id": str(line.get("sim_drawing_id") or ""),
        "generation": gen,
        "chart_kind": RE_HEDGE_REAL_KIND,
        "rehedge_qty": resolved.get("qty"),
    }
    session_doc["order_map"] = omap
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    lc["rehedge_order_id"] = oid
    lc["rehedge_submitted_qty"] = str(resolved.get("qty") or format(expected_qty, "f"))
    lc["rehedge_submitted_trigger"] = resolved.get("trigger_price") or format(expected_trigger, "f")
    if resolved.get("order_link_id"):
        lc["rehedge_order_link_id"] = resolved["order_link_id"]
    session_doc["hedge_lifecycle_p1hfg"] = lc
    if preview and line:
        line["exchange_order_id"] = oid
        line["exchange_trigger_price"] = resolved.get("trigger_price")
        line["trigger_price_exchange"] = resolved.get("trigger_price")
    return {**resolved, "bound": True, "live_line_ref": live_line_ref}


def _resolve_new_rehedge_order(
    *,
    symbol: str,
    open_orders_before: list[dict[str, Any]],
    open_orders_after: list[dict[str, Any]],
    expected_qty: Decimal,
    expected_trigger: Decimal,
    order_link_id: str,
) -> dict[str, Any]:
    before_ids = {str(r.get("orderId") or "") for r in open_orders_before}
    link = str(order_link_id or "").strip()
    for row in open_orders_after:
        oid = str(row.get("orderId") or row.get("order_id") or "")
        if not oid:
            continue
        rlink = str(row.get("orderLinkId") or row.get("order_link_id") or "")
        if link and rlink == link:
            return _row_to_resolved(symbol, row, expected_qty, expected_trigger)
        if oid not in before_ids and str(row.get("side") or "") == "Sell":
            if row.get("reduceOnly") not in (True, "true", "True", 1):
                return _row_to_resolved(symbol, row, expected_qty, expected_trigger)
    return {"ok": False, "reason": "rehedge_order_not_found_in_open_book"}


def _row_to_resolved(
    symbol: str,
    row: dict[str, Any],
    expected_qty: Decimal,
    expected_trigger: Decimal,
) -> dict[str, Any]:
    from .hlm_instrument_precision_v1 import round_trade_price

    trig_raw = row.get("triggerPrice") or row.get("trigger_price") or format(expected_trigger, "f")
    try:
        trig = format(round_trade_price(symbol.upper(), Decimal(str(trig_raw))), "f")
    except Exception:
        trig = str(trig_raw)
    qty = str(row.get("qty") or format(expected_qty, "f"))
    return {
        "ok": True,
        "order_id": str(row.get("orderId") or row.get("order_id") or ""),
        "order_link_id": row.get("orderLinkId") or row.get("order_link_id"),
        "trigger_price": trig,
        "qty": qty,
    }