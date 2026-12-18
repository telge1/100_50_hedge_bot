"""Typed public market price observations (read-only)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class MarketPriceFreshness(str, Enum):
    """Consumer-safe freshness — not interchangeable with auth or position truth."""

    FRESH = "fresh"
    STALE = "stale"
    MISSING = "missing"
    MALFORMED = "malformed"
    ZERO = "zero"
    DISCONNECTED = "disconnected"


class MarketPriceKind(str, Enum):
    LAST = "last"
    MARK = "mark"
    BID = "bid"
    ASK = "ask"


@dataclass(frozen=True, slots=True)
class MarketPriceField:
    """Single price axis — absent kinds stay explicit (no last/mark substitution)."""

    kind: MarketPriceKind
    value: Decimal | None
    present: bool
    freshness: MarketPriceFreshness


@dataclass(frozen=True, slots=True)
class MarketPriceSnapshot:
    symbol: str
    source: str
    last: MarketPriceField
    mark: MarketPriceField
    bid: MarketPriceField
    ask: MarketPriceField
    exchange_time_ms: int | None
    observed_at_monotonic: float
    observed_at_utc_iso: str
    connectivity: MarketPriceFreshness
    correlation_id: str | None = None

    def field(self, kind: MarketPriceKind) -> MarketPriceField:
        if kind == MarketPriceKind.LAST:
            return self.last
        if kind == MarketPriceKind.MARK:
            return self.mark
        if kind == MarketPriceKind.BID:
            return self.bid
        return self.ask

    @property
    def usable_last(self) -> Decimal | None:
        if self.last.freshness != MarketPriceFreshness.FRESH or not self.last.present:
            return None
        return self.last.value