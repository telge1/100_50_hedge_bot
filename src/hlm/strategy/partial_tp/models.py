"""Typed inputs for Partial TP (F2) quantity calculation."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

# F2 — 25 percentage points of Q0 (not 25% of current short).
DEFAULT_PARTIAL_TP_Q0_FRACTION = Decimal("0.25")


@dataclass(frozen=True, slots=True)
class PartialTpQuantityInput:
    """Confirmed reference qty (Q0). Caller must supply; calculator does not infer positions."""

    confirmed_original_qty: Decimal
    qty_step: Decimal | None = None