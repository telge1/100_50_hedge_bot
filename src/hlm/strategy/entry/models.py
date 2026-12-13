"""Typed inputs for Entry quantity and limit price calculation."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class EntryQtyResolveInput:
    """Snapshot inputs for main long/short open qty (baseline ``resolve_action_qty``)."""

    planned_q0: Decimal
    long_qty: Decimal
    short_qty: Decimal
    variant: str
    adopt_existing_long: bool = False
    qty_step: Decimal | None = None
    primary_side: str = "long"


@dataclass(frozen=True, slots=True)
class EntryLimitPriceInput:
    raw_limit_price: Decimal
    tick_size: Decimal
    price_decimal_places: int


@dataclass(frozen=True, slots=True)
class EntryStrategyValidationInput:
    symbol: str
    planned_long_qty_raw: Any
    entry_type_raw: Any
    limit_price_raw: Any = None