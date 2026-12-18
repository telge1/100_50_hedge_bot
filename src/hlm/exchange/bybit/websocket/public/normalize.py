"""Normalize Bybit public ticker payloads into distinct price fields."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from .models import MarketPriceField, MarketPriceFreshness, MarketPriceKind


def _parse_decimal(val: Any) -> tuple[Decimal | None, MarketPriceFreshness]:
    if val is None or val == "":
        return None, MarketPriceFreshness.MISSING
    try:
        d = Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return None, MarketPriceFreshness.MALFORMED
    if d <= 0:
        return d, MarketPriceFreshness.ZERO
    return d, MarketPriceFreshness.FRESH


def _field(kind: MarketPriceKind, raw: dict[str, Any], *keys: str) -> MarketPriceField:
    for key in keys:
        if key in raw:
            value, status = _parse_decimal(raw.get(key))
            return MarketPriceField(kind=kind, value=value, present=True, freshness=status)
    return MarketPriceField(kind=kind, value=None, present=False, freshness=MarketPriceFreshness.MISSING)


def normalize_linear_ticker_row(raw: dict[str, Any]) -> dict[MarketPriceKind, MarketPriceField]:
    """Map Bybit linear ticker row — never copies last into mark or vice versa."""
    return {
        MarketPriceKind.LAST: _field(MarketPriceKind.LAST, raw, "lastPrice", "last_price"),
        MarketPriceKind.MARK: _field(MarketPriceKind.MARK, raw, "markPrice", "mark_price"),
        MarketPriceKind.BID: _field(MarketPriceKind.BID, raw, "bid1Price", "bidPrice", "bid_price"),
        MarketPriceKind.ASK: _field(MarketPriceKind.ASK, raw, "ask1Price", "askPrice", "ask_price"),
    }


def extract_exchange_time_ms(raw: dict[str, Any]) -> int | None:
    for key in ("ts", "time", "updatedTime", "updated_time"):
        if key in raw:
            try:
                return int(str(raw[key]))
            except (TypeError, ValueError):
                continue
    return None