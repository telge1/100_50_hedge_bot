"""Shared accounting numerics (P5A / setup ledger convention)."""

from __future__ import annotations

from decimal import Decimal

from hlm.core.fee_policy import CONSERVATIVE_TAKER_FEE_RATE

DEFAULT_TAKER_FEE_RATE = CONSERVATIVE_TAKER_FEE_RATE
POSITION_IDX_LONG = 1
POSITION_IDX_SHORT = 2
ZERO = Decimal("0")