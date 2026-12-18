"""Typed inputs for Re-Hedge (F4) and dynamic opening qty calculation."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class RehedgeTargetInput:
    """F4 snapshot — Q0 (original long reference) vs current short hedge leg."""

    original_long_qty: Decimal
    current_short_qty: Decimal
    qty_step: Decimal | None = None


@dataclass(frozen=True, slots=True)
class InitialRehedgeQtyInput:
    """Automatic Re-Hedge open qty from confirmed legs and outstanding partial TP."""

    long_qty: Decimal
    short_qty: Decimal
    pending_partial_tp: Decimal
    qty_step: Decimal | None = None
    primary_side: str = "long"


@dataclass(frozen=True, slots=True)
class RequiredRehedgeQtyInput:
    """Post–Close-Rest / qty-amend target from legs and other open Re-Hedge orders."""

    long_qty: Decimal
    short_qty: Decimal
    pending_other_open: Decimal
    qty_step: Decimal | None = None
    primary_side: str = "long"