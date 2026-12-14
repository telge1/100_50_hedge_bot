"""Typed inputs for Hedge Open quantity (F1) calculation."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

DEFAULT_HEDGE_OPEN_FRACTION = Decimal("0.5")
DEFAULT_QTY_QUANTIZE = Decimal("0.00000001")


@dataclass(frozen=True, slots=True)
class HedgeOpenQuantityInput:
    """Confirmed primary reference quantity (Q0). Caller must not infer missing positions."""

    confirmed_original_qty: Decimal
    qty_step: Decimal | None = None


@dataclass(frozen=True, slots=True)
class EmergencyHedgeQtyInput:
    """Confirmed long and short leg quantities for G1 gap sizing."""

    current_long_qty: Decimal
    current_short_qty: Decimal
    qty_step: Decimal | None = None


@dataclass(frozen=True, slots=True)
class EmergencyHedgeGapInput:
    """Primary vs hedge leg quantities for direction-neutral G1 gap sizing."""

    primary_qty: Decimal
    hedge_qty: Decimal
    qty_step: Decimal | None = None