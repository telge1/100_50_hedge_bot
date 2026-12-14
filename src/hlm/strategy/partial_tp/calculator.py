"""Pure Partial TP (F2) quantity — 25 percentage points of Q0."""

from __future__ import annotations

from decimal import Decimal

from hlm.strategy.hedge.calculator import round_qty

from .models import DEFAULT_PARTIAL_TP_Q0_FRACTION, PartialTpQuantityInput

_Q = Decimal


def _to_decimal(x: Decimal | str | float | int) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def partial_close_25_qty(original_long_qty: Decimal, *, step: Decimal | None = None) -> Decimal:
    """F2 — 25 percentage points of primary Q0 (legacy param name ``original_long_qty``)."""
    q = _to_decimal(original_long_qty) * DEFAULT_PARTIAL_TP_Q0_FRACTION
    return round_qty(q, step=step)


def partial_close_primary_q0_qty(primary_q0: Decimal, *, step: Decimal | None = None) -> Decimal:
    """F2 alias — shared formula for LONG or SHORT primary."""
    return partial_close_25_qty(primary_q0, step=step)


def compute_partial_tp_qty(inp: PartialTpQuantityInput) -> Decimal:
    """Explicit-input wrapper; same formula as ``partial_close_25_qty``."""
    return partial_close_25_qty(inp.confirmed_original_qty, step=inp.qty_step)