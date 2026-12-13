"""Pure Hedge Open quantity math (F1) and quantity rounding."""

from __future__ import annotations

from decimal import ROUND_DOWN, Decimal

from .models import DEFAULT_HEDGE_OPEN_FRACTION, DEFAULT_QTY_QUANTIZE, HedgeOpenQuantityInput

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
    """F1 — 50 % of Q0 (confirmed primary reference qty)."""
    q = _to_decimal(original_long_qty) * DEFAULT_HEDGE_OPEN_FRACTION
    return round_qty(q, step=step)


def compute_hedge_open_qty(inp: HedgeOpenQuantityInput) -> Decimal:
    """Explicit-input wrapper; same formula as ``initial_hedge_qty``."""
    return initial_hedge_qty(inp.confirmed_original_qty, step=inp.qty_step)