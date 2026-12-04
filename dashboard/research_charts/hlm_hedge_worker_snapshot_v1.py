"""P1HF-J — fresh exchange open-order rows for hedge worker cancel reconciliation."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def fetch_worker_open_orders(symbol: str, executor: Any | None = None) -> list[dict[str, Any]]:
    """Prefer executor snapshot; fall back to readonly bundle (no writes)."""
    sym = symbol.upper()
    if executor is not None:
        try:
            rows = executor.fetch_open_orders(sym, category="linear")
            if rows is not None:
                return [dict(r) if isinstance(r, dict) else r for r in list(rows)]
        except Exception:
            pass
    try:
        from .hlm_bybit_readonly_v1 import fetch_open_orders

        bundle = fetch_open_orders(sym)
        if isinstance(bundle, dict) and bundle.get("ok"):
            return list(bundle.get("orders") or [])
    except Exception:
        pass
    return []


def should_run_p1hfg_worker_tick(
    *,
    allow_dependent: bool,
    observe_only: bool,
    hedge_gate_on: bool,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    open_orders: list[dict[str, Any]],
    setup_id: str,
    long_qty_hint: Any,
) -> tuple[bool, str]:
    """Run hedge tick for normal lifecycle or cancel-on-long-flat when mapped hedges remain."""
    if observe_only:
        return False, "observe_only"
    if not hedge_gate_on:
        return False, "hedge_execution_gate_off"
    if allow_dependent:
        return True, "dependent_orders_allowed"
    try:
        lq = Decimal(str(long_qty_hint or "0"))
    except Exception:
        lq = Decimal("0")
    if lq > 0:
        return False, "long_positive_without_dependent_gate"
    from .hlm_hedge_open_cancel_v1 import plan_open_hedge_cancels

    plan = plan_open_hedge_cancels(
        session_doc=session_doc,
        open_orders=open_orders,
        setup_id=setup_id,
        preview=preview,
    )
    if int(plan.get("pending_count") or 0) > 0:
        return True, "cancel_on_long_flat"
    return False, "no_hedge_work"