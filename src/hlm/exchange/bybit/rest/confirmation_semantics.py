"""REST snapshot semantic checks for WS-triggered confirmation."""

from __future__ import annotations

from decimal import Decimal

from hlm.exchange.bybit.websocket.private.recovery_boundary import RestConfirmationSemanticHint

from .models import ComposedExchangeSnapshot, SnapshotSection


def _dec(x: str | None) -> Decimal:
    if not x:
        return Decimal("0")
    try:
        return Decimal(str(x))
    except Exception:
        return Decimal("0")


def _position_size(snap: ComposedExchangeSnapshot, position_idx: int) -> Decimal:
    pos = snap.positions
    if pos is None or not pos.ok:
        return Decimal("0")
    for leg in (*pos.long_legs, *pos.short_legs):
        if leg.position_idx == position_idx:
            return _dec(leg.size)
    return Decimal("0")


def _find_order(snap: ComposedExchangeSnapshot, order_id: str):
    oo = snap.open_orders
    if oo is None or not oo.ok:
        return None
    for order in oo.orders:
        if order.order_id == order_id:
            return order
    return None


def evaluate_semantic_confirmation(
    hint: RestConfirmationSemanticHint,
    snap: ComposedExchangeSnapshot,
) -> tuple[bool, str | None]:
    """Corroborate WS-observed change with REST facts — not absence alone."""
    sym = hint.symbol.strip().upper()
    if snap.symbol.upper() != sym:
        return False, "semantic_symbol_mismatch"

    if hint.kind in ("order_fill", "order_partial", "order_update"):
        if SnapshotSection.OPEN_ORDERS not in snap.request.requested_sections:
            return False, "open_orders_not_requested"
        order = _find_order(snap, hint.order_id or "") if hint.order_id else None
        if order is None:
            if hint.kind == "order_fill" and hint.min_cum_exec_qty:
                pos_ok = False
                if hint.position_idx is not None:
                    pos_ok = _position_size(snap, hint.position_idx) >= _dec(hint.min_position_size)
                if not pos_ok:
                    return False, "order_missing_and_position_unchanged"
                return True, None
            return False, "order_missing_on_rest"
        if hint.expected_order_status and order.order_status != hint.expected_order_status:
            if hint.kind == "order_fill" and order.order_status == "PartiallyFilled":
                pass
            elif order.order_status != hint.expected_order_status:
                return False, "order_status_mismatch"
        if hint.min_cum_exec_qty and _dec(order.cum_exec_qty) < _dec(hint.min_cum_exec_qty):
            return False, "cum_exec_below_ws"
        return True, None

    if hint.kind == "position_change":
        if SnapshotSection.POSITIONS not in snap.request.requested_sections:
            return False, "positions_not_requested"
        if hint.position_idx is None:
            return False, "position_idx_required"
        size = _position_size(snap, hint.position_idx)
        if hint.min_position_size and size < _dec(hint.min_position_size):
            return False, "position_size_below_ws"
        return True, None

    return False, f"unknown_semantic_kind:{hint.kind}"