"""In-memory idempotent hedge-setup fill ledger (simulation only)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from .hlm_setup_actions_v1 import (
    HEDGE_CLOSE_25,
    HEDGE_CLOSE_REST,
    HEDGE_FINAL_CLOSE,
    HEDGE_OPEN_50,
    MAIN_LONG_CLOSE,
    MAIN_LONG_OPEN,
    MAIN_SHORT_OPEN,
    RE_HEDGE_50,
)

_D = Decimal
_FEE = Decimal("0.00055")
_ZERO = Decimal("0")
_IDX_LONG = 1
_IDX_SHORT = 2


@dataclass(frozen=True)
class HlmSetupFill:
    hedge_setup_id: str
    symbol: str
    execution_id: str
    order_id: str | None
    order_link_id: str | None
    timestamp: str
    side: str
    position_idx: int
    action: str
    qty: Decimal
    fill_price: Decimal
    fee: Decimal | None
    fee_currency: str
    data_source: str
    funding_delta: Decimal = field(default_factory=lambda: _ZERO)

    def to_dict(self) -> dict[str, Any]:
        return {
            "hedge_setup_id": self.hedge_setup_id,
            "symbol": self.symbol,
            "execution_id": self.execution_id,
            "order_id": self.order_id,
            "order_link_id": self.order_link_id,
            "timestamp": self.timestamp,
            "side": self.side,
            "positionIdx": self.position_idx,
            "action": self.action,
            "qty": format(self.qty, "f"),
            "fill_price": format(self.fill_price, "f"),
            "fee": format(self.fee, "f") if self.fee is not None else None,
            "fee_currency": self.fee_currency,
            "data_source": self.data_source,
            "funding_delta": format(self.funding_delta, "f"),
        }


@dataclass
class HlmAccountingState:
    hedge_setup_id: str
    symbol: str
    original_main_position_qty: Decimal | None
    long_qty: Decimal
    long_avg: Decimal | None
    short_qty: Decimal
    short_avg: Decimal | None
    realized_gross_pnl: Decimal
    fees_paid: Decimal
    funding_net: Decimal
    fill_count: int
    ledger_revision: str
    data_source: str
    accounting_status: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "hedge_setup_id": self.hedge_setup_id,
            "symbol": self.symbol,
            "original_main_position_qty": (
                format(self.original_main_position_qty, "f")
                if self.original_main_position_qty is not None
                else None
            ),
            "long_qty": format(self.long_qty, "f"),
            "long_avg": format(self.long_avg, "f") if self.long_avg is not None else None,
            "short_qty": format(self.short_qty, "f"),
            "short_avg": format(self.short_avg, "f") if self.short_avg is not None else None,
            "realized_gross_pnl": format(self.realized_gross_pnl, "f"),
            "fees_paid": format(self.fees_paid, "f"),
            "funding_net": format(self.funding_net, "f"),
            "fill_count": self.fill_count,
            "ledger_revision": self.ledger_revision,
            "data_source": self.data_source,
            "accounting_status": self.accounting_status,
        }


def _fee_on_notional(notional: Decimal) -> Decimal:
    return (notional * _FEE).quantize(Decimal("0.00000001"))


def _revision(fills: list[HlmSetupFill]) -> str:
    h = hashlib.sha256()
    for f in fills:
        h.update(f.execution_id.encode())
        h.update(f.action.encode())
        h.update(format(f.qty, "f").encode())
    return h.hexdigest()[:16]


def _open_long(state: HlmAccountingState, fill: HlmSetupFill) -> None:
    notional = fill.qty * fill.fill_price
    fee = fill.fee if fill.fee is not None else _fee_on_notional(notional)
    state.fees_paid += fee
    if state.original_main_position_qty is None:
        state.original_main_position_qty = fill.qty
    if state.long_qty <= 0:
        state.long_avg = fill.fill_price
        state.long_qty = fill.qty
    else:
        total = state.long_qty + fill.qty
        state.long_avg = (
            (state.long_qty * (state.long_avg or _ZERO) + fill.qty * fill.fill_price) / total
        ).quantize(Decimal("0.00000001"))
        state.long_qty = total


def _close_long(state: HlmAccountingState, fill: HlmSetupFill) -> None:
    if fill.qty > state.long_qty:
        raise ValueError("close long exceeds position")
    avg = state.long_avg or _ZERO
    state.realized_gross_pnl += (fill.qty * (fill.fill_price - avg)).quantize(Decimal("0.00000001"))
    notional = fill.qty * fill.fill_price
    fee = fill.fee if fill.fee is not None else _fee_on_notional(notional)
    state.fees_paid += fee
    state.long_qty -= fill.qty
    if state.long_qty <= 0:
        state.long_qty = _ZERO
        state.long_avg = None


def _open_short(state: HlmAccountingState, fill: HlmSetupFill) -> None:
    notional = fill.qty * fill.fill_price
    fee = fill.fee if fill.fee is not None else _fee_on_notional(notional)
    state.fees_paid += fee
    if state.short_qty <= 0:
        state.short_avg = fill.fill_price
        state.short_qty = fill.qty
    else:
        total = state.short_qty + fill.qty
        state.short_avg = (
            (state.short_qty * (state.short_avg or _ZERO) + fill.qty * fill.fill_price) / total
        ).quantize(Decimal("0.00000001"))
        state.short_qty = total


def _close_short(state: HlmAccountingState, fill: HlmSetupFill) -> None:
    if fill.qty > state.short_qty:
        raise ValueError("close short exceeds position")
    avg = state.short_avg or _ZERO
    state.realized_gross_pnl += (fill.qty * (avg - fill.fill_price)).quantize(Decimal("0.00000001"))
    notional = fill.qty * fill.fill_price
    fee = fill.fee if fill.fee is not None else _fee_on_notional(notional)
    state.fees_paid += fee
    state.short_qty -= fill.qty
    if state.short_qty <= 0:
        state.short_qty = _ZERO
        state.short_avg = None


def apply_fill(state: HlmAccountingState, fill: HlmSetupFill, *, seen: set[str]) -> bool:
    """Apply one fill; return False if duplicate execution_id (idempotent no-op)."""
    if fill.execution_id in seen:
        return False
    if fill.symbol.upper() != state.symbol.upper():
        raise ValueError("fill symbol mismatch")
    if fill.hedge_setup_id != state.hedge_setup_id:
        raise ValueError("fill setup mismatch")
    seen.add(fill.execution_id)
    state.funding_net += fill.funding_delta
    action = fill.action
    if action in (MAIN_LONG_OPEN,):
        if fill.position_idx != _IDX_LONG:
            raise ValueError("long open requires positionIdx 1")
        _open_long(state, fill)
    elif action in (HEDGE_OPEN_50, RE_HEDGE_50):
        if fill.position_idx == _IDX_LONG:
            _open_long(state, fill)
        elif fill.position_idx == _IDX_SHORT:
            _open_short(state, fill)
        else:
            raise ValueError("hedge open requires positionIdx 1 or 2")
    elif action == MAIN_SHORT_OPEN:
        if fill.position_idx != _IDX_SHORT:
            raise ValueError("short open requires positionIdx 2")
        _open_short(state, fill)
    elif action in (HEDGE_CLOSE_25, HEDGE_CLOSE_REST, HEDGE_FINAL_CLOSE):
        if fill.position_idx == _IDX_SHORT:
            _close_short(state, fill)
        elif fill.position_idx == _IDX_LONG:
            _close_long(state, fill)
        else:
            raise ValueError("hedge close requires positionIdx 1 or 2")
    elif action == MAIN_LONG_CLOSE:
        if fill.position_idx != _IDX_LONG:
            raise ValueError("long close requires positionIdx 1")
        _close_long(state, fill)
    else:
        raise ValueError(f"unknown action {action!r}")
    state.fill_count += 1
    return True


def replay_ledger(
    fills: list[HlmSetupFill],
    *,
    hedge_setup_id: str,
    symbol: str,
    data_source: str = "SIMULATION",
) -> HlmAccountingState:
    sym = symbol.strip().upper()
    state = HlmAccountingState(
        hedge_setup_id=hedge_setup_id,
        symbol=sym,
        original_main_position_qty=None,
        long_qty=_ZERO,
        long_avg=None,
        short_qty=_ZERO,
        short_avg=None,
        realized_gross_pnl=_ZERO,
        fees_paid=_ZERO,
        funding_net=_ZERO,
        fill_count=0,
        ledger_revision="",
        data_source=data_source,
        accounting_status="ok",
    )
    seen: set[str] = set()
    # Tie-break on list index so fills in the same UTC second replay in ingest order (sim lab).
    ordered = [f for _, f in sorted(enumerate(fills), key=lambda ie: (ie[1].timestamp, ie[0], ie[1].execution_id))]
    for fill in ordered:
        apply_fill(state, fill, seen=seen)
    state.ledger_revision = _revision(ordered)
    return state


def replay_ledger_prefix(
    fills: list[HlmSetupFill],
    *,
    hedge_setup_id: str,
    symbol: str,
    through_step: int,
    data_source: str = "SIMULATION",
) -> HlmAccountingState:
    subset = [f for _, f in sorted(enumerate(fills), key=lambda ie: (ie[1].timestamp, ie[0], ie[1].execution_id))][
        :through_step
    ]
    return replay_ledger(subset, hedge_setup_id=hedge_setup_id, symbol=symbol, data_source=data_source)