"""Confirm conditional hedge stop trigger amend — exchange row triggerPrice, not ACK-only."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price


def _row_trigger_price(symbol: str, row: dict[str, Any]) -> Decimal | None:
    raw = row.get("triggerPrice") or row.get("trigger_price")
    if raw in (None, ""):
        return None
    try:
        return round_trade_price(symbol.upper(), Decimal(str(raw)))
    except Exception:
        return None


def _find_row(open_orders: list[dict[str, Any]], *, order_id: str) -> dict[str, Any] | None:
    oid = str(order_id or "").strip()
    for row in open_orders:
        if str(row.get("orderId") or "") == oid:
            return row
    return None


def _trace_confirm_ret(operation: str, sym: str, out: dict[str, Any], *, order_id: str) -> dict[str, Any]:
    try:
        from .hlm_execution_trace_v1 import trace_order_confirmation_result

        trace_order_confirmation_result(
            operation=operation,
            symbol=sym,
            result=out,
            order_id=order_id,
            source="confirm_hedge_conditional_trigger_amend",
        )
    except Exception:
        pass
    return out


def confirm_hedge_conditional_trigger_amend(
    order_manager: Any,
    *,
    symbol: str,
    order_id: str,
    expected_trigger: str,
    open_orders: list[dict[str, Any]] | None = None,
    timeout: float = 1.5,
    poll_sec: float = 0.12,
) -> dict[str, Any]:
    sym = symbol.upper()
    want = round_trade_price(sym, Decimal(str(expected_trigger)))
    oid = str(order_id or "").strip()
    deadline = time.perf_counter() + max(0.1, float(timeout))
    rows = list(open_orders or [])
    while time.perf_counter() < deadline:
        if not rows:
            try:
                rows = list(order_manager.fetch_open_orders(sym, category="linear") or [])
            except Exception:
                rows = []
        row = _find_row(rows, order_id=oid)
        if row:
            got = _row_trigger_price(sym, row)
            st = str(row.get("orderStatus") or "")
            if got is not None and got == want:
                return _trace_confirm_ret(
                    "amend",
                    sym,
                    {
                        "ok": True,
                        "confirmed": True,
                        "trigger_price_exchange": format(got, "f"),
                        "requested_price": format(want, "f"),
                        "confirmed_price": format(got, "f"),
                        "expected_trigger": format(want, "f"),
                        "order_status": st,
                        "order_row": row,
                    },
                    order_id=oid,
                )
            if st.lower() in ("triggered", "filled", "deactivated"):
                return _trace_confirm_ret(
                    "amend",
                    sym,
                    {
                        "ok": False,
                        "confirmed": False,
                        "reason": "order_no_longer_untriggered",
                        "order_status": st,
                        "needs_reconcile": True,
                    },
                    order_id=oid,
                )
        time.sleep(poll_sec)
        rows = []
    return _trace_confirm_ret(
        "amend",
        sym,
        {"ok": False, "confirmed": False, "reason": "trigger_price_confirm_timeout", "needs_reconcile": True},
        order_id=oid,
    )