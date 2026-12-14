"""Pure Hedge Open quantity math (F1) and quantity rounding."""

from __future__ import annotations

from decimal import ROUND_DOWN, Decimal

from .models import (
    DEFAULT_HEDGE_OPEN_FRACTION,
    DEFAULT_QTY_QUANTIZE,
    EmergencyHedgeGapInput,
    EmergencyHedgeQtyInput,
    HedgeOpenQuantityInput,
)

_Q = Decimal


def _to_decimal(x: Decimal | str | float | int) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def round_qty(qty: Decimal, *, step: Decimal | None) -> Decimal:
    if step is None or step <= 0:
        return qty.quantize(DEFAULT_QTY_QUANTIZE, rounding=ROUND_DOWN)
    if qty <= 0:
        return Decimal("0")
    n = (qty / step).to_integral_value(rounding=ROUND_DOWN)
    return (n * step).quantize(step, rounding=ROUND_DOWN)


def initial_hedge_qty(original_long_qty: Decimal, *, step: Decimal | None = None) -> Decimal:
    """F1 — 50 % of primary Q0 (parameter name legacy; value is primary reference qty)."""
    q = _to_decimal(original_long_qty) * DEFAULT_HEDGE_OPEN_FRACTION
    return round_qty(q, step=step)


def primary_hedge_open_qty(primary_q0: Decimal, *, step: Decimal | None = None) -> Decimal:
    """F1 alias — same shared formula for LONG or SHORT primary."""
    return initial_hedge_qty(primary_q0, step=step)


def compute_hedge_open_qty(inp: HedgeOpenQuantityInput) -> Decimal:
    """Explicit-input wrapper; same formula as ``initial_hedge_qty``."""
    return initial_hedge_qty(inp.confirmed_original_qty, step=inp.qty_step)


def emergency_hedge_gap_qty(
    primary_qty: Decimal,
    hedge_qty: Decimal,
    *,
    step: Decimal | None = None,
) -> Decimal:
    """G1 — max(0, primary − hedge) toward balanced primary/hedge, rounded down to qty step."""
    gap = _to_decimal(primary_qty) - _to_decimal(hedge_qty)
    if gap <= 0:
        return Decimal("0")
    return round_qty(gap, step=step)


def emergency_hedge_qty(
    current_long_qty: Decimal,
    current_short_qty: Decimal,
    *,
    step: Decimal | None = None,
) -> Decimal:
    """G1 LONG-primary legacy bridge — primary=long leg, hedge=short leg (unchanged contract)."""
    return emergency_hedge_gap_qty(current_long_qty, current_short_qty, step=step)


def compute_emergency_hedge_qty(inp: EmergencyHedgeQtyInput) -> Decimal:
    return emergency_hedge_qty(inp.current_long_qty, inp.current_short_qty, step=inp.qty_step)


def compute_emergency_hedge_gap_qty(inp: EmergencyHedgeGapInput) -> Decimal:
    return emergency_hedge_gap_qty(inp.primary_qty, inp.hedge_qty, step=inp.qty_step)