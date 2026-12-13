"""Typed inputs for Close Rest quantity and trigger calculation."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class CloseRestOffsetParseInput:
    raw: str | None
    apply_legacy_migration: bool = True


@dataclass(frozen=True, slots=True)
class CloseRestTriggerInput:
    hedge_open_price: Decimal
    offset_raw: str | None = None
    strategy: dict[str, Any] | None = None
    tick_size: Decimal | None = None
    price_decimal_places: int | None = None


@dataclass(frozen=True, slots=True)
class CloseRestQtyInput:
    long_qty: Decimal
    short_qty: Decimal
    short_primary: bool = False
    qty_step: Decimal | None = None