"""P1HF-J/K — fresh exchange open-order rows for hedge worker cancel reconciliation."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

OPEN_ORDERS_SNAPSHOT_UNAVAILABLE = "OPEN_ORDERS_SNAPSHOT_UNAVAILABLE"


@dataclass(frozen=True)
class WorkerOpenOrdersSnapshot:
    """Failed fetch must not be treated as an empty order book."""

    ok: bool
    orders: tuple[dict[str, Any], ...]
    error: str | None = None
    source: str | None = None

    def as_list(self) -> list[dict[str, Any]]:
        return list(self.orders)


def fetch_worker_open_orders(symbol: str, executor: Any | None = None) -> WorkerOpenOrdersSnapshot:
    """Prefer executor snapshot; fall back to readonly bundle (no writes)."""
    sym = symbol.upper()
    errors: list[str] = []
    if executor is not None:
        try:
            rows = executor.fetch_open_orders(sym, category="linear")
            if rows is not None:
                normalized = [dict(r) if isinstance(r, dict) else r for r in list(rows)]
                return WorkerOpenOrdersSnapshot(ok=True, orders=tuple(normalized), source="executor")
            errors.append("executor_returned_none")
        except Exception as exc:
            errors.append(f"executor:{exc!s}"[:120])
    try:
        from .hlm_bybit_readonly_v1 import fetch_open_orders

        bundle = fetch_open_orders(sym)
        if isinstance(bundle, dict) and bundle.get("ok"):
            rows = list(bundle.get("orders") or [])
            return WorkerOpenOrdersSnapshot(ok=True, orders=tuple(rows), source="readonly_bundle")
        if isinstance(bundle, dict):
            errors.append(str(bundle.get("error") or "readonly_not_ok")[:120])
        else:
            errors.append("readonly_invalid_bundle")
    except Exception as exc:
        errors.append(f"readonly:{exc!s}"[:120])
    return WorkerOpenOrdersSnapshot(
        ok=False,
        orders=(),
        error="; ".join(errors) if errors else "open_orders_unavailable",
        source=None,
    )


def should_run_p1hfg_worker_tick(
    *,
    allow_dependent: bool,
    observe_only: bool,
    hedge_gate_on: bool,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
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

    if not open_orders_snapshot_ok:
        plan = plan_open_hedge_cancels(
            session_doc=session_doc,
            open_orders=None,
            setup_id=setup_id,
            preview=preview,
            open_orders_snapshot_ok=False,
        )
        if int(plan.get("pending_count") or 0) > 0:
            return True, "cancel_on_long_flat_snapshot_required"
        return False, "open_orders_snapshot_unavailable"
    plan = plan_open_hedge_cancels(
        session_doc=session_doc,
        open_orders=open_orders,
        setup_id=setup_id,
        preview=preview,
        open_orders_snapshot_ok=True,
    )
    if int(plan.get("pending_count") or 0) > 0:
        return True, "cancel_on_long_flat"
    return False, "no_hedge_work"