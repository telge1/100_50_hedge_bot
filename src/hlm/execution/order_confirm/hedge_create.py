"""REAL hedge stop-market create confirmation — Untriggered is success (not terminal poll)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from hlm.execution.order_confirm.entry_create import _find_open_row
from hlm.reconciliation.constants import TERMINAL_STATUSES, normalize_order_status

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


# Bybit conditional / stop orders waiting for trigger (not terminal).
CONDITIONAL_LIVE_STATUSES: frozenset[str] = frozenset(
    {
        "untriggered",
        "new",
        "active",
        "created",
        "notactive",
        "deactivated",  # rare; treated as not-open below
    }
)


def _is_short_close_buy_stop_body(body: dict[str, Any] | None) -> bool:
    if not body:
        return False
    trig = body.get("triggerPrice") or body.get("trigger_price")
    if trig in (None, ""):
        return False
    side = str(body.get("side") or "").strip().lower()
    try:
        idx = int(body.get("positionIdx") or body.get("position_idx") or 0)
    except (TypeError, ValueError):
        idx = 0
    otype = str(body.get("orderType") or "").strip().lower()
    ro = body.get("reduceOnly") in (True, "true", "True", 1)
    return side == "buy" and idx == 2 and otype in ("market", "") and ro


def _is_hedge_stop_market_body(body: dict[str, Any] | None) -> bool:
    if not body:
        return False
    trig = body.get("triggerPrice") or body.get("trigger_price")
    if trig in (None, ""):
        return False
    side = str(body.get("side") or "").strip().lower()
    try:
        idx = int(body.get("positionIdx") or body.get("position_idx") or 0)
    except (TypeError, ValueError):
        idx = 0
    otype = str(body.get("orderType") or "").strip().lower()
    reduce_only = body.get("reduceOnly") in (True, "true", "True", 1)
    if otype in ("market", "") and (
        (side == "sell" and idx == 2)
        or (side == "buy" and idx == 1 and not reduce_only)
    ):
        return True
    return _is_short_close_buy_stop_body(body)


def _fetch_open_rows(order_manager: Any, symbol: str) -> list[dict[str, Any]]:
    sym = symbol.upper()
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    if hasattr(order_manager, "fetch_open_orders_direct"):
        for order_filter in ("StopOrder", "Order"):
            try:
                part = order_manager.fetch_open_orders_direct(sym, order_filter=order_filter) or []
            except Exception:
                part = []
            for item in part:
                info = item.get("info") if isinstance(item, dict) and item.get("info") else item
                if not isinstance(info, dict):
                    continue
                oid = str(info.get("orderId") or "")
                if oid and oid in seen:
                    continue
                if oid:
                    seen.add(oid)
                rows.append(info)
        return rows
    try:
        raw = list(order_manager.fetch_open_orders(sym, category="linear") or [])
    except Exception:
        return []
    for row in raw:
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _rounded_trigger(symbol: str, row: dict[str, Any]) -> Decimal | None:
    raw = row.get("triggerPrice") or row.get("trigger_price")
    if raw in (None, ""):
        return None
    try:
        return round_trade_price(symbol.upper(), Decimal(str(raw)))
    except Exception:
        return None


def _row_matches_hedge_conditional(
    row: dict[str, Any],
    *,
    symbol: str,
    expected_qty: str | None,
    want_trigger: Decimal,
    order_id: str | None,
    order_link_id: str | None,
    expected_side: str | None = None,
    expected_position_idx: int | None = None,
    expected_reduce_only: bool | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    st = _norm_status(str(row.get("orderStatus") or ""))
    side = str(row.get("side") or "").strip().lower()
    try:
        idx = int(row.get("positionIdx") or 0)
    except (TypeError, ValueError):
        idx = 0
    reduce_only = row.get("reduceOnly") in (True, "true", "True", 1)
    row_sym = str(row.get("symbol") or sym).upper()
    trig = _rounded_trigger(sym, row)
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
    trigger_by = str(row.get("triggerBy") or "").strip() or "LastPrice"
    cancelled = st in TERMINAL_STATUSES and st not in ("filled",)
    conditional_live = st in CONDITIONAL_LIVE_STATUSES and not cancelled
    if side == "sell":
        side_ok = idx == 2
    elif side == "buy":
        side_ok = (
            (idx == 2 and reduce_only)
            or (idx == 1 and not reduce_only)
        )
    else:
        side_ok = False
    if expected_side is not None:
        side_ok = side_ok and side == expected_side.strip().lower()
    if expected_reduce_only is not None:
        side_ok = side_ok and reduce_only == expected_reduce_only
    return {
        "symbol_ok": row_sym == sym,
        "side_ok": side_ok,
        "position_idx_ok": idx == (
            expected_position_idx if expected_position_idx is not None else 2
        ),
        "trigger_ok": trig is not None and trig == want_trigger,
        "qty_ok": qty_ok,
        "id_ok": id_ok,
        "link_ok": link_ok,
        "trigger_by_ok": trigger_by.lower() in ("lastprice", "last", ""),
        "status_norm": st,
        "conditional_live": conditional_live,
        "row_trigger": trig,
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
            source="confirm_hedge_stop_market_create",
        )
    return out


def confirm_hedge_stop_market_create(
    order_manager: Any,
    *,
    symbol: str,
    order_id: str | None,
    order_link_id: str | None,
    expected_trigger: str,
    expected_qty: str | None = None,
    expected_side: str | None = None,
    expected_position_idx: int | None = None,
    expected_reduce_only: bool | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    timeout: float = 1.1,
    poll_sec: float = 0.1,
) -> dict[str, Any]:
    """Confirm conditional hedge via open/stop book row; Untriggered = placement success."""
    sym = symbol.upper()
    try:
        want_trig = round_trade_price(sym, Decimal(str(expected_trigger)))
    except Exception:
        return _trace_confirm_ret(
            "create",
            sym,
            {"ok": False, "create_confirmed": False, "reason": "invalid_expected_trigger"},
            order_id=order_id,
            order_link_id=order_link_id,
        )

    timing = current_start_timing()
    orders = list(open_orders or [])
    fetched_once = open_orders is not None

    def _load() -> list[dict[str, Any]]:
        nonlocal fetched_once
        if fetched_once and orders:
            return orders
        fetched_once = True
        if timing:
            timing.note_rest_read(1)
        return _fetch_open_rows(order_manager, sym)

    def _verdict(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
        row = _find_open_row(rows, order_id=order_id, order_link_id=order_link_id)
        if not row:
            return None
        checks = _row_matches_hedge_conditional(
            row,
            symbol=sym,
            expected_qty=expected_qty,
            want_trigger=want_trig,
            order_id=order_id,
            order_link_id=order_link_id,
            expected_side=expected_side,
            expected_position_idx=expected_position_idx,
            expected_reduce_only=expected_reduce_only,
        )
        st = checks["status_norm"]
        if st == "filled":
            if expected_position_idx is not None and not all(
                checks[k] for k in (
                    "symbol_ok", "side_ok", "position_idx_ok",
                    "id_ok", "link_ok",
                )
            ):
                return {"_pending": True, "row": row, "checks": checks}
            return {
                "ok": True,
                "create_confirmed": True,
                "conditional_confirmed": True,
                "filled_on_create": True,
                "terminal_confirmed": True,
                "status": row.get("orderStatus"),
                "normalized_status": st,
                "via": "open_orders",
                "order_id": row.get("orderId"),
                "order_link_id": row.get("orderLinkId"),
                "trigger_price": format(checks["row_trigger"], "f") if checks["row_trigger"] else None,
                "row": row,
                "checks": checks,
            }
        if st in TERMINAL_STATUSES and st not in CONDITIONAL_LIVE_STATUSES:
            return {
                "ok": False,
                "create_confirmed": False,
                "terminal_confirmed": True,
                "status": row.get("orderStatus"),
                "normalized_status": st,
                "via": "open_orders",
                "order_id": row.get("orderId"),
                "order_link_id": row.get("orderLinkId"),
                "row": row,
                "checks": checks,
            }
        all_ok = all(
            checks[k]
            for k in (
                "symbol_ok",
                "side_ok",
                "position_idx_ok",
                "trigger_ok",
                "qty_ok",
                "id_ok",
                "link_ok",
            )
        )
        if all_ok and checks["conditional_live"]:
            out: dict[str, Any] = {
                "ok": True,
                "create_confirmed": True,
                "conditional_confirmed": True,
                "terminal_confirmed": False,
                "status": row.get("orderStatus"),
                "normalized_status": st,
                "via": "open_orders",
                "order_id": row.get("orderId"),
                "order_link_id": row.get("orderLinkId"),
                "trigger_price": format(checks["row_trigger"], "f") if checks["row_trigger"] else None,
                "trigger_by": row.get("triggerBy") or "LastPrice",
                "row": row,
                "checks": checks,
            }
            if timing:
                timing.mark("conditional_confirmation")
            return out
        return {"_pending": True, "row": row, "checks": checks}

    deadline = time.monotonic() + max(0.0, float(timeout))
    last: dict[str, Any] | None = None
    while True:
        rows = orders if orders else _load()
        if not orders and rows:
            orders = rows
        v = _verdict(rows)
        if v and not v.get("_pending"):
            return _trace_confirm_ret(
                "create",
                sym,
                v,
                order_id=order_id,
                order_link_id=order_link_id,
            )
        if v and v.get("_pending"):
            last = v
        if time.monotonic() >= deadline:
            break
        time.sleep(poll_sec)
        orders = []

    if last and last.get("row"):
        return _trace_confirm_ret(
            "create",
            sym,
            {
                "ok": False,
                "create_confirmed": False,
                "status": "UNKNOWN_RECONCILIATION_REQUIRED",
                "reason": "conditional_fields_not_confirmed_before_timeout",
                "order_status": last["row"].get("orderStatus"),
                "checks": last.get("checks"),
                "last_open": last["row"],
                "order_id": last["row"].get("orderId"),
                "order_link_id": last["row"].get("orderLinkId"),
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
            "reason": "conditional_open_order_not_found",
            "note": "missing stop/conditional row after create ACK",
            "order_id": order_id,
            "order_link_id": order_link_id,
        },
        order_id=order_id,
        order_link_id=order_link_id,
    )
