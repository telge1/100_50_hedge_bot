"""Classify order lifecycle from REST open book + history (no missing-open inference)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from hlm.exchange.bybit.rest.models import HistoricalOrderSnapshot, OpenOrderSnapshot

from .constants import OPEN_STATUSES, TERMINAL_STATUSES, OrderLifecycleState, normalize_order_status
from .contracts import OrderCorrelationKey


def _dec(val: str | None) -> Decimal:
    if val is None or val == "":
        return Decimal("0")
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


def classify_order_lifecycle(
    *,
    open_order: OpenOrderSnapshot | None,
    history_order: HistoricalOrderSnapshot | None,
    transport_acknowledged: bool = False,
    open_book_complete: bool = True,
    history_complete: bool = True,
) -> tuple[OrderLifecycleState, str | None, dict[str, str | bool]]:
    """
    Never treat absent open-book row as cancel/fill proof without history confirmation.
    """
    meta: dict[str, str | bool] = {}
    row = history_order
    source = "order_history" if history_order else None
    if open_order and not history_order:
        st_open = normalize_order_status(open_order.order_status)
        cum = _dec(open_order.cum_exec_qty)
        leaves = _dec(open_order.leaves_qty)
        meta["via"] = "open_orders"
        meta["order_status"] = open_order.order_status
        if st_open in TERMINAL_STATUSES:
            return _terminal_state(st_open, cum, leaves, meta)
        if st_open in OPEN_STATUSES or cum > 0 or leaves > 0:
            if cum > 0 and leaves > 0:
                return OrderLifecycleState.PARTIALLY_FILLED, None, meta
            return OrderLifecycleState.OPEN, None, meta
        return OrderLifecycleState.UNRESOLVED, "open_status_unrecognized", meta

    if history_order:
        st = normalize_order_status(history_order.order_status)
        cum = _dec(history_order.cum_exec_qty)
        leaves = _dec(history_order.leaves_qty)
        meta["via"] = source or "order_history"
        meta["order_status"] = history_order.order_status
        if st in TERMINAL_STATUSES:
            return _terminal_state(st, cum, leaves, meta)
        if st in OPEN_STATUSES:
            if cum > 0 and leaves > 0:
                return OrderLifecycleState.PARTIALLY_FILLED, None, meta
            return OrderLifecycleState.OPEN, None, meta
        return OrderLifecycleState.UNRESOLVED, "history_status_unrecognized", meta

    if transport_acknowledged:
        return OrderLifecycleState.ACKNOWLEDGED, None, {"via": "transport_ack"}

    if not open_book_complete or not history_complete:
        return OrderLifecycleState.UNRESOLVED, "rest_history_incomplete", meta

    return OrderLifecycleState.UNRESOLVED, "no_order_proof", meta


def _terminal_state(
    st: str,
    cum: Decimal,
    leaves: Decimal,
    meta: dict[str, str | bool],
) -> tuple[OrderLifecycleState, str | None, dict[str, str | bool]]:
    if st == "filled" or (cum > 0 and leaves == 0 and st not in ("cancelled", "rejected")):
        return OrderLifecycleState.FILLED, None, meta
    if st == "rejected":
        return OrderLifecycleState.REJECTED, None, meta
    if st in ("cancelled", "deactivated", "partiallyfilledcanceled"):
        if cum > 0:
            meta["partial_before_cancel"] = True
        return OrderLifecycleState.CANCELLED, None, meta
    if cum > 0:
        return OrderLifecycleState.PARTIALLY_FILLED, None, meta
    return OrderLifecycleState.UNRESOLVED, "terminal_unclassified", meta


def find_open_order(
    orders: tuple[OpenOrderSnapshot, ...],
    key: OrderCorrelationKey,
) -> OpenOrderSnapshot | None:
    for order in orders:
        if key.matches_order(
            order_id=order.order_id,
            order_link_id=order.order_link_id,
            position_idx=order.position_idx,
        ):
            return order
    return None


def find_history_order(
    orders: tuple[HistoricalOrderSnapshot, ...],
    key: OrderCorrelationKey,
) -> HistoricalOrderSnapshot | None:
    for order in orders:
        if key.matches_order(
            order_id=order.order_id,
            order_link_id=order.order_link_id,
            position_idx=order.position_idx,
        ):
            return order
    return None

