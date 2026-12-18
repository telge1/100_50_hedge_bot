"""Limit entry create confirmation — New/open row match; not terminal polling."""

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
    order_id: str | None,
    order_link_id: str | None,
) -> dict[str, Any] | None:
    oid = str(order_id or "").strip() or None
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


def _row_matches_expectations(
    row: dict[str, Any],
    *,
    symbol: str,
    expected_side: str,
    expected_position_idx: int,
    want_px: Decimal,
    expected_qty: str | None,
    order_id: str | None,
    order_link_id: str | None,
) -> dict[str, Any]:
    sym = symbol.upper()
    side = str(row.get("side") or "").strip()
    try:
        idx = int(row.get("positionIdx") or 0)
    except (TypeError, ValueError):
        idx = 0
    row_sym = str(row.get("symbol") or sym).upper()
    row_px = _rounded_row_price(sym, row)
    qty_ok = True
    if expected_qty:
        try:
            exp = Decimal(str(expected_qty))
            leaves = Decimal(str(row.get("leavesQty") or row.get("qty") or "0"))
            qty_ok = leaves == exp or leaves > 0
        except Exception:
            qty_ok = False
    oid = str(order_id or "").strip() or None
    link = str(order_link_id or "").strip() or None
    id_ok = not oid or str(row.get("orderId") or "") == oid
    link_ok = not link or str(row.get("orderLinkId") or "") == link
    return {
        "symbol_ok": row_sym == sym,
        "side_ok": side.lower() == expected_side.lower(),
        "position_idx_ok": idx == expected_position_idx,
        "price_ok": row_px is not None and row_px == want_px,
        "qty_ok": qty_ok,
        "id_ok": id_ok,
        "link_ok": link_ok,
        "row_px": row_px,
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
            source="confirm_entry_limit_create",
        )
    return out


def confirm_entry_limit_create(
    order_manager: Any,
    *,
    symbol: str,
    order_id: str | None,
    order_link_id: str | None,
    expected_price: str,
    expected_qty: str | None = None,
    expected_side: str = "Buy",
    expected_position_idx: int = 1,
    open_orders: list[dict[str, Any]] | None = None,
    timeout: float = 1.25,
    poll_sec: float = 0.12,
) -> dict[str, Any]:
    """Confirm GTC limit create via open-order row (ACK alone insufficient)."""
    sym = symbol.upper()
    try:
        want_px = round_trade_price(sym, Decimal(str(expected_price)))
    except Exception:
        return _trace_confirm_ret(
            "create",
            sym,
            {
                "ok": False,
                "create_confirmed": False,
                "reason": "invalid_expected_price",
            },
            order_id=order_id,
            order_link_id=order_link_id,
        )

    timing = current_start_timing()
    orders = list(open_orders or [])
    fetched_once = open_orders is not None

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
        row = _find_open_row(rows, order_id=order_id, order_link_id=order_link_id)
        if not row:
            return None
        cls = _classify_row(row)
        checks = _row_matches_expectations(
            row,
            symbol=sym,
            expected_side=expected_side,
            expected_position_idx=expected_position_idx,
            want_px=want_px,
            expected_qty=expected_qty,
            order_id=order_id,
            order_link_id=order_link_id,
        )
        if cls["filled"] and checks["symbol_ok"] and checks["side_ok"] and checks["id_ok"]:
            return {
                "ok": True,
                "create_confirmed": True,
                "filled_during_create": True,
                "terminal_confirmed": True,
                "status": row.get("orderStatus"),
                "normalized_status": cls["status_norm"],
                "via": "open_orders",
                "order_id": row.get("orderId"),
                "order_link_id": row.get("orderLinkId"),
                "row": row,
            }
        if cls["cancelled"]:
            return {
                "ok": False,
                "create_confirmed": False,
                "cancelled_during_create": True,
                "terminal_confirmed": True,
                "status": row.get("orderStatus"),
                "normalized_status": cls["status_norm"],
                "via": "open_orders",
                "order_id": row.get("orderId"),
                "row": row,
            }
        all_ok = all(
            checks[k]
            for k in ("symbol_ok", "side_ok", "position_idx_ok", "price_ok", "qty_ok", "id_ok", "link_ok")
        )
        if all_ok and cls["open_ok"]:
            out: dict[str, Any] = {
                "ok": True,
                "create_confirmed": True,
                "terminal_confirmed": False,
                "status": row.get("orderStatus"),
                "normalized_status": cls["status_norm"],
                "via": "open_orders",
                "order_id": row.get("orderId"),
                "order_link_id": row.get("orderLinkId"),
                "price": format(checks["row_px"], "f") if checks["row_px"] else None,
                "row": row,
            }
            if cls["partial"]:
                out["partial_fill"] = True
            return out
        return {"_pending": True, "row": row, "checks": checks, "cls": cls}

    deadline = time.monotonic() + max(0.0, float(timeout))
    last_pending: dict[str, Any] | None = None
    while True:
        rows = orders if orders else _load_open()
        if not orders and rows:
            orders = rows
        verdict = _evaluate(rows)
        if verdict and not verdict.get("_pending"):
            if verdict.get("create_confirmed") and timing:
                timing.mark("order_confirmation")
            return _trace_confirm_ret(
                "create",
                sym,
                verdict,
                order_id=order_id,
                order_link_id=order_link_id,
            )
        if verdict and verdict.get("_pending"):
            last_pending = verdict
        if time.monotonic() >= deadline:
            break
        time.sleep(poll_sec)
        orders = []

    if last_pending and last_pending.get("row"):
        return _trace_confirm_ret(
            "create",
            sym,
            {
                "ok": False,
                "create_confirmed": False,
                "status": "UNKNOWN_RECONCILIATION_REQUIRED",
                "reason": "create_fields_not_confirmed_before_timeout",
                "order_status": last_pending["row"].get("orderStatus"),
                "checks": last_pending.get("checks"),
                "last_open": last_pending["row"],
            },
            order_id=order_id,
            order_link_id=order_link_id,
        )
    return _trace_confirm_ret(
        "create",
        sym,
        {
            "ok": False,
            "create_confirmed": False,
            "status": "UNKNOWN_RECONCILIATION_REQUIRED",
            "reason": "open_order_not_found",
            "note": "missing open row after create ACK",
        },
        order_id=order_id,
        order_link_id=order_link_id,
    )
