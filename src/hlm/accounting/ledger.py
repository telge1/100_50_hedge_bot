"""Idempotent fill ledger replay — authoritative body (``hlm_setup_ledger_v1`` bridge)."""

from __future__ import annotations

import hashlib
from decimal import Decimal

from hlm.core.fee_policy import fee_on_executed_notional

from .actions import (
    HEDGE_CLOSE_25,
    HEDGE_CLOSE_REST,
    HEDGE_FINAL_CLOSE,
    HEDGE_OPEN_50,
    MAIN_LONG_CLOSE,
    MAIN_LONG_OPEN,
    MAIN_SHORT_CLOSE,
    MAIN_SHORT_OPEN,
    RE_HEDGE_50,
)
from .constants import POSITION_IDX_LONG, POSITION_IDX_SHORT, ZERO
from .models import AccountingFill, AccountingState

EXEC_ORDER_COMPOSITE_SEP = "#eo#"


def accounting_fill_identity_key(fill: AccountingFill) -> str:
    """Internal dedupe key — ledger ``execution_id`` stays the exchange execId."""
    eid = str(fill.execution_id or "").strip()
    oid = str(fill.order_id or "").strip() if fill.order_id else ""
    if not eid:
        return ""
    if EXEC_ORDER_COMPOSITE_SEP in eid:
        return eid
    if oid:
        return f"{eid}{EXEC_ORDER_COMPOSITE_SEP}{oid}"
    return eid


def fee_on_notional(notional: Decimal) -> Decimal:
    """Legacy helper — prefer ``fee_on_executed_notional`` with qty and price."""
    from hlm.core.fee_policy import CONSERVATIVE_TAKER_FEE_RATE

    return (notional * CONSERVATIVE_TAKER_FEE_RATE).quantize(Decimal("0.00000001"))


def resolve_fill_fee(fill: AccountingFill) -> Decimal:
    """Conservative strategy accounting fee (ignores exchange ``fill.fee`` — see ``FEE_POLICY.md``)."""
    return fee_on_executed_notional(qty=fill.qty, execution_price=fill.fill_price)


def ledger_revision(fills: list[AccountingFill]) -> str:
    h = hashlib.sha256()
    for f in fills:
        h.update(f.execution_id.encode())
        h.update(f.action.encode())
        h.update(format(f.qty, "f").encode())
    return h.hexdigest()[:16]


def _open_long(state: AccountingState, fill: AccountingFill) -> None:
    fee = resolve_fill_fee(fill)
    state.fees_paid += fee
    if state.original_main_position_qty is None:
        state.original_main_position_qty = fill.qty
    if state.long_qty <= 0:
        state.long_avg = fill.fill_price
        state.long_qty = fill.qty
    else:
        total = state.long_qty + fill.qty
        state.long_avg = (
            (state.long_qty * (state.long_avg or ZERO) + fill.qty * fill.fill_price) / total
        ).quantize(Decimal("0.00000001"))
        state.long_qty = total


def _close_long(state: AccountingState, fill: AccountingFill) -> None:
    if fill.qty > state.long_qty:
        raise ValueError("close long exceeds position")
    avg = state.long_avg or ZERO
    state.realized_gross_pnl += (fill.qty * (fill.fill_price - avg)).quantize(Decimal("0.00000001"))
    fee = resolve_fill_fee(fill)
    state.fees_paid += fee
    state.long_qty -= fill.qty
    if state.long_qty <= 0:
        state.long_qty = ZERO
        state.long_avg = None


def _open_short(state: AccountingState, fill: AccountingFill) -> None:
    fee = resolve_fill_fee(fill)
    state.fees_paid += fee
    if state.short_qty <= 0:
        state.short_avg = fill.fill_price
        state.short_qty = fill.qty
    else:
        total = state.short_qty + fill.qty
        state.short_avg = (
            (state.short_qty * (state.short_avg or ZERO) + fill.qty * fill.fill_price) / total
        ).quantize(Decimal("0.00000001"))
        state.short_qty = total


def _close_short(state: AccountingState, fill: AccountingFill) -> None:
    if fill.qty > state.short_qty:
        raise ValueError("close short exceeds position")
    avg = state.short_avg or ZERO
    state.realized_gross_pnl += (fill.qty * (avg - fill.fill_price)).quantize(Decimal("0.00000001"))
    fee = resolve_fill_fee(fill)
    state.fees_paid += fee
    state.short_qty -= fill.qty
    if state.short_qty <= 0:
        state.short_qty = ZERO
        state.short_avg = None


def apply_fill(state: AccountingState, fill: AccountingFill, *, seen: set[str]) -> bool:
    """Apply one fill; return False if duplicate accounting identity (idempotent no-op)."""
    identity = accounting_fill_identity_key(fill)
    if identity in seen:
        return False
    if fill.symbol.upper() != state.symbol.upper():
        raise ValueError("fill symbol mismatch")
    if fill.hedge_setup_id != state.hedge_setup_id:
        raise ValueError("fill setup mismatch")
    seen.add(identity)
    state.funding_net += fill.funding_delta
    action = fill.action
    if action in (MAIN_LONG_OPEN,):
        if fill.position_idx != POSITION_IDX_LONG:
            raise ValueError("long open requires positionIdx 1")
        _open_long(state, fill)
    elif action in (HEDGE_OPEN_50, RE_HEDGE_50):
        if fill.position_idx == POSITION_IDX_LONG:
            _open_long(state, fill)
        elif fill.position_idx == POSITION_IDX_SHORT:
            _open_short(state, fill)
        else:
            raise ValueError("hedge open requires positionIdx 1 or 2")
    elif action == MAIN_SHORT_OPEN:
        if fill.position_idx != POSITION_IDX_SHORT:
            raise ValueError("short open requires positionIdx 2")
        _open_short(state, fill)
    elif action in (HEDGE_CLOSE_25, HEDGE_CLOSE_REST, HEDGE_FINAL_CLOSE):
        if fill.position_idx == POSITION_IDX_SHORT:
            _close_short(state, fill)
        elif fill.position_idx == POSITION_IDX_LONG:
            _close_long(state, fill)
        else:
            raise ValueError("hedge close requires positionIdx 1 or 2")
    elif action == MAIN_LONG_CLOSE:
        if fill.position_idx != POSITION_IDX_LONG:
            raise ValueError("long close requires positionIdx 1")
        _close_long(state, fill)
    elif action == MAIN_SHORT_CLOSE:
        if fill.position_idx != POSITION_IDX_SHORT:
            raise ValueError("short close requires positionIdx 2")
        _close_short(state, fill)
    else:
        raise ValueError(f"unknown action {action!r}")
    state.fill_count += 1
    return True


def _sort_fills(fills: list[AccountingFill]) -> list[AccountingFill]:
    return [f for _, f in sorted(enumerate(fills), key=lambda ie: (ie[1].timestamp, ie[0], ie[1].execution_id))]


def replay_ledger(
    fills: list[AccountingFill],
    *,
    hedge_setup_id: str,
    symbol: str,
    data_source: str = "SIMULATION",
) -> AccountingState:
    sym = symbol.strip().upper()
    state = AccountingState(
        hedge_setup_id=hedge_setup_id,
        symbol=sym,
        original_main_position_qty=None,
        long_qty=ZERO,
        long_avg=None,
        short_qty=ZERO,
        short_avg=None,
        realized_gross_pnl=ZERO,
        fees_paid=ZERO,
        funding_net=ZERO,
        fill_count=0,
        ledger_revision="",
        data_source=data_source,
        accounting_status="ok",
    )
    seen: set[str] = set()
    ordered = _sort_fills(fills)
    for fill in ordered:
        apply_fill(state, fill, seen=seen)
    state.ledger_revision = ledger_revision(ordered)
    return state


def replay_ledger_prefix(
    fills: list[AccountingFill],
    *,
    hedge_setup_id: str,
    symbol: str,
    through_step: int,
    data_source: str = "SIMULATION",
) -> AccountingState:
    subset = _sort_fills(fills)[:through_step]
    return replay_ledger(subset, hedge_setup_id=hedge_setup_id, symbol=symbol, data_source=data_source)