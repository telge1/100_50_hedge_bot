"""Derive exchange-normalized prices from operator/calculator raw decimals."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from hlm.strategy.close_rest import format_close_rest_trigger_price, round_close_rest_trigger_price


@dataclass(frozen=True, slots=True)
class ChartPricePrecision:
    tick_size: Decimal
    price_decimal_places: int


def project_trigger_to_exchange(*, trigger_price_raw: str, precision: ChartPricePrecision) -> str:
    raw = Decimal(str(trigger_price_raw).strip().replace(",", "."))
    rounded = round_close_rest_trigger_price(raw, tick_size=precision.tick_size)
    return format_close_rest_trigger_price(rounded, decimal_places=precision.price_decimal_places)