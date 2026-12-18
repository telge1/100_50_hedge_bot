"""Limit-amend confirmation — New + matching price/qty; not a terminal poll."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from hlm.reconciliation.constants import OPEN_STATUSES, TERMINAL_STATUSES, normalize_order_status

_norm_status = normalize_order_status
from hlm.execution.execution_runtime_ports import (
    current_entry_amend_timing,
    current_start_timing,
    round_trade_price,
    trace_order_confirmation_result,
)


import time
from decimal import Decimal
from typing import Any



def _find_open_row(
    open_orders: list[dict[str, Any]],
    *,
    order_id: str,
    order_link_id: str | None,
) -> dict[str, Any] | None:
    oid = str(order_id or "").strip()
    link = str(order_link_id or "").strip() or None
    for row in open_orders:
        if oid and str(row.get("orderId") or "") == oid:
            return row
    if link:
        for row in open_orders:
            if str(row.get("orderLinkId") or "") == link:
                return row
    return None


def _rounded_row_price(symbol: str, row: dict[str, Any]) -> Decimal | None:
    raw = row.get("price")
    if raw in (None, ""):
        return None
    try:
        return round_trade_price(symbol.upper(), Decimal(str(raw)))
    except Exception:
        return None


def _qty_matches(row: dict[str, Any], expected_qty: str | None) -> bool:
    if not expected_qty:
        return True
    try:
        exp = Decimal(str(expected_qty))
        leaves = Decimal(str(row.get("leavesQty") or row.get("qty") or "0"))
        return leaves == exp
    except Exception:
        return False


def _classify_row(row: dict[str, Any]) -> dict[str, Any]:
    st = _norm_status(str(row.get("orderStatus") or ""))
    cum = Decimal(str(row.get("cumExecQty") or "0"))
    leaves = Decimal(str(row.get("leavesQty") or row.get("qty") or "0"))
    filled = st == "filled" or (leaves <= 0 and cum > 0)
    cancelled = st in TERMINAL_STATUSES and not filled
    partial = st == "partiallyfilled" or (cum > 0 and leaves > 0)
    open_ok = st in OPEN_STATUSES or (st == "partiallyfilled" and leaves > 0)
    return {
        "status_norm": st,
        "filled": filled,
        "cancelled": cancelled,
        "partial": partial,
        "open_ok": open_ok,
    }


def _trace_confirm_ret(
    operation: str,
    sym: str,
    out: dict[str, Any],
    *,
    order_id: str | None = None,
    order_link_id: str | None = None,
) -> dict[str, Any]:
    trace_order_confirmation_result(
            operation=operation,
            symbol=sym,
            result=out,
            order_id=order_id,
            order_link_id=order_link_id,
            source="confirm_entry_limit_amend",
        )
    return out


def confirm_entry_limit_amend(
    order_manager: Any,
    *,
    symbol: str,
    order_id: str,
    order_link_id: str | None,
    expected_price: str,
    expected_qty: str | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    timeout: float = 1.25,
    poll_sec: float = 0.12,
) -> dict[str, Any]:
    """Confirm amend via open-order price (ACK alone is insufficient)."""
    sym = symbol.upper()
    oid = str(order_id or "").strip()
    link = str(order_link_id or "").strip() or None
    try:
        want_px = round_trade_price(sym, Decimal(str(expected_price)))
    except Exception:
        return _trace_confirm_ret(
            "amend",
            sym,
            {"ok": False, "price_confirmed": False, "reason": "invalid_expected_price"},
            order_id=oid,
            order_link_id=link,
        )

    timing = current_entry_amend_timing()
    orders = list(open_orders or [])
    fetched_once = bool(open_orders is not None)

    def _load_open() -> list[dict[str, Any]]:
        nonlocal fetched_once
        if fetched_once and orders:
            return orders
        fetched_once = True
        if timing:
            timing.note_rest_read(1)
        try:
            return list(order_manager.fetch_open_orders(sym, category="linear") or [])
        except Exception as exc:
            return [{"_fetch_error": str(exc)[:120]}]

    def _evaluate(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
        if rows and isinstance(rows[0], dict) and rows[0].get("_fetch_error"):
            return None
        row = _find_open_row(rows, order_id=oid, order_link_id=link)
        if not row:
            return None
        cls = _classify_row(row)
        row_px = _rounded_row_price(sym, row)
        price_ok = row_px is not None and row_px == want_px
        qty_ok = _qty_matches(row, expected_qty)
        id_ok = str(row.get("orderId") or "") == oid or (not oid and link)
        link_ok = not link or str(row.get("orderLinkId") or "") == link
        if cls["filled"]:
            return {
                "ok": False,
                "price_confirmed": False,
                "filled_during_amend": True,
                "needs_reconcile": True,
                "status": row.get("orderStatus"),
                "normalized_status": cls["status_norm"],
                "via": "open_orders",
                "order_id": row.get("orderId"),
                "row": row,
            }
        if cls["cancelled"]:
            return {
                "ok": False,
                "price_confirmed": False,
                "cancelled_during_amend": True,
                "needs_reconcile": True,
                "status": row.get("orderStatus"),
                "normalized_status": cls["status_norm"],
                "via": "open_orders",
                "order_id": row.get("orderId"),
                "row": row,
            }
        if price_ok and qty_ok and id_ok and link_ok and cls["open_ok"]:
            out = {
                "ok": True,
                "price_confirmed": True,
                "terminal_confirmed": False,
                "status": row.get("orderStatus"),
                "normalized_status": cls["status_norm"],
                "via": "open_orders",
                "order_id": row.get("orderId"),
                "order_link_id": row.get("orderLinkId"),
                "price": format(row_px, "f"),
                "requested_price": format(want_px, "f"),
                "confirmed_price": format(row_px, "f"),
                "row": row,
            }
            if cls["partial"]:
                out["partial_fill"] = True
            return out
        return {
            "_pending": True,
            "row": row,
            "price_ok": price_ok,
            "cls": cls,
        }

    deadline = time.monotonic() + max(0.0, float(timeout))
    last_pending: dict[str, Any] | None = None
    while True:
        rows = orders if orders else _load_open()
        if not orders and rows:
            orders = rows
        verdict = _evaluate(rows)
        if verdict and not verdict.get("_pending"):
            if verdict.get("price_confirmed") and timing:
                timing.note_price_confirmed()
            return _trace_confirm_ret("amend", sym, verdict, order_id=oid, order_link_id=link)
        if verdict and verdict.get("_pending"):
            last_pending = verdict
        if time.monotonic() >= deadline:
            break
        time.sleep(poll_sec)
        orders = []

    if last_pending and last_pending.get("row"):
        row = last_pending["row"]
        return _trace_confirm_ret(
            "amend",
            sym,
            {
                "ok": False,
                "price_confirmed": False,
                "status": "UNKNOWN_RECONCILIATION_REQUIRED",
                "reason": "price_not_confirmed_before_timeout",
                "order_status": row.get("orderStatus"),
                "last_open": row,
            },
            order_id=oid,
            order_link_id=link,
        )
    return _trace_confirm_ret(
        "amend",
        sym,
        {
            "ok": False,
            "price_confirmed": False,
            "status": "UNKNOWN_RECONCILIATION_REQUIRED",
            "reason": "open_order_not_found",
            "note": "missing open row after amend ACK",
        },
        order_id=oid,
        order_link_id=link,
    )
