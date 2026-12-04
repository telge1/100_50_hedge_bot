"""REAL Long Limit entry — canonical POST /v5/order/amend (price only)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_entry_dedup_v1 import matching_setup_open_orders
from .hlm_live_order_terminal_v1 import _norm_status
from .hlm_live_pending_entry_v1 import pending_entry_session_active
from .hlm_live_trigger_guard_v1 import trigger_block_for_last_price
from .hlm_live_price_snapshot_v1 import fetch_live_price_snapshot
from .hlm_order_ownership_v1 import filter_setup_orders


def resolve_entry_open_order(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any],
    open_orders: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    row = (session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    oid = str(row.get("order_id") or "").strip()
    link = str(row.get("order_link_id") or "").strip()
    orders = list(open_orders or [])
    if oid:
        for o in orders:
            if str(o.get("orderId") or "") == oid:
                return o
    if link:
        for o in orders:
            if str(o.get("orderLinkId") or "") == link:
                return o
    matched = matching_setup_open_orders(orders, setup_id=setup_id, entry_row=row)
    if not matched:
        setup_rows = filter_setup_orders(orders, setup_id.replace("-live", ""))
        for o in setup_rows:
            if str(o.get("side") or "").lower() == "buy" and str(o.get("orderType") or "").lower() == "limit":
                if int(o.get("positionIdx") or 0) in (0, 1):
                    return o
    return matched[0] if matched else None


def entry_amend_preflight(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any],
    open_orders: list[dict[str, Any]] | None,
    new_price_raw: Decimal,
    last_price: Decimal | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    if session.get("entry_cancelled"):
        return {"ok": False, "blocked": True, "reason": "entry_cancelled"}
    if session.get("entry_amend_inflight"):
        return {"ok": False, "blocked": True, "reason": "entry_amend_inflight"}
    if not pending_entry_session_active(session) and not session.get("real_session_active"):
        if str(session.get("entry_submit_status") or "") not in (
            "EXCHANGE_ACCEPTED",
            "UNKNOWN_RECONCILIATION_REQUIRED",
            "ORDER_CONFIRMED",
        ):
            return {"ok": False, "blocked": True, "reason": "no_pending_entry_ownership"}

    open_row = resolve_entry_open_order(
        symbol=sym, setup_id=setup_id, session=session, open_orders=open_orders
    )
    if not open_row:
        return {"ok": False, "blocked": True, "reason": "no_open_entry_order_on_exchange"}

    st = _norm_status(str(open_row.get("orderStatus") or ""))
    leaves = Decimal(str(open_row.get("leavesQty") or open_row.get("qty") or "0"))
    cum = Decimal(str(open_row.get("cumExecQty") or "0"))
    if st == "filled" or (leaves <= 0 and cum > 0):
        return {"ok": False, "blocked": True, "reason": "entry_order_already_filled", "needs_reconcile": True}

    px = round_trade_price(sym, new_price_raw)
    if px <= 0:
        return {"ok": False, "blocked": True, "reason": "invalid_limit_price"}

    prices = fetch_live_price_snapshot(sym)
    if last_price is not None:
        prices.last_price = last_price
    would_cross = trigger_block_for_last_price(
        trigger_price=px,
        trigger_direction="up",
        trigger_by="LastPrice",
        prices=prices,
    )
    if would_cross and would_cross.get("blocked"):
        return {
            "ok": False,
            "blocked": True,
            "reason": "limit_would_execute_immediately",
            "confirm_required": True,
            **would_cross,
        }

    oid = str(open_row.get("orderId") or "").strip()
    if not oid:
        return {"ok": False, "blocked": True, "reason": "entry_reconciliation_required"}

    return {
        "ok": True,
        "rounded_price": format(px, "f"),
        "order_id": oid,
        "order_link_id": open_row.get("orderLinkId"),
        "leaves_qty": format(leaves, "f"),
        "order_status": open_row.get("orderStatus"),
    }


def amend_result_to_session_updates(
    *,
    session: dict[str, Any],
    preflight: dict[str, Any],
    amend_out: dict[str, Any],
    rounded_price: str,
) -> dict[str, Any]:
    om = dict(session.get("order_map") or {})
    row = dict(om.get(LIVE_ENTRY_REF) or {})
    if preflight.get("order_id"):
        row["order_id"] = str(preflight["order_id"])
    if preflight.get("order_link_id"):
        row["order_link_id"] = str(preflight["order_link_id"])
    row["confirmed_limit_price"] = rounded_price
    om[LIVE_ENTRY_REF] = row
    session["order_map"] = om
    session["entry_amend_inflight"] = False
    session["entry_limit_price_exchange"] = rounded_price
    if amend_out.get("ok") and amend_out.get("exchange_success"):
        session["entry_submit_status"] = session.get("entry_submit_status") or "EXCHANGE_ACCEPTED"
    return session