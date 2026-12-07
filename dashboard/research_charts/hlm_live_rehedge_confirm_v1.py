"""Confirm conditional Re-Hedge qty amend on open book."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from .hlm_hedge_targets_v1 import round_qty
from .hlm_live_exchange_snapshot_v1 import qty_step


def _trace_confirm_ret(operation: str, sym: str, out: dict[str, Any], *, order_id: str | None) -> dict[str, Any]:
    try:
        from .hlm_execution_trace_v1 import trace_order_confirmation_result

        trace_order_confirmation_result(
            operation=operation,
            symbol=sym,
            result=out,
            order_id=order_id,
            source="confirm_hedge_conditional_qty_amend",
        )
    except Exception:
        pass
    return out


def confirm_hedge_conditional_qty_amend(
    order_manager: Any,
    *,
    symbol: str,
    order_id: str,
    expected_qty: str,
    open_orders: list[dict[str, Any]] | None = None,
    timeout: float = 1.5,
    poll_sec: float = 0.12,
) -> dict[str, Any]:
    sym = symbol.upper()
    step = qty_step(sym)
    want = round_qty(Decimal(str(expected_qty)), step=step)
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
            got_raw = row.get("qty") or row.get("leavesQty")
            try:
                got = round_qty(Decimal(str(got_raw)), step=step)
            except Exception:
                got = None
            st = str(row.get("orderStatus") or "")
            if got is not None and got == want:
                return _trace_confirm_ret(
                    "amend",
                    sym,
                    {
                        "ok": True,
                        "confirmed": True,
                        "qty_exchange": format(got, "f"),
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
        {"ok": False, "confirmed": False, "reason": "qty_confirm_timeout", "needs_reconcile": True},
        order_id=oid,
    )


def _find_row(open_orders: list[dict[str, Any]], *, order_id: str) -> dict[str, Any] | None:
    oid = str(order_id or "").strip()
    for row in open_orders:
        if str(row.get("orderId") or "") == oid:
            return row
    return None