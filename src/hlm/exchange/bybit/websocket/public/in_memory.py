"""Deterministic in-memory public price port for tests."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .models import MarketPriceField, MarketPriceFreshness, MarketPriceKind, MarketPriceSnapshot
from .port import PublicMarketPricePort


@dataclass
class InMemoryPublicMarketPricePort:
    snapshots: dict[str, MarketPriceSnapshot] = field(default_factory=dict)
    default_connectivity: MarketPriceFreshness = MarketPriceFreshness.MISSING

    def read_snapshot(self, symbol: str, *, correlation_id: str | None = None) -> MarketPriceSnapshot:
        sym = symbol.strip().upper()
        if sym in self.snapshots:
            base = self.snapshots[sym]
            return MarketPriceSnapshot(
                symbol=base.symbol,
                source=base.source,
                last=base.last,
                mark=base.mark,
                bid=base.bid,
                ask=base.ask,
                exchange_time_ms=base.exchange_time_ms,
                observed_at_monotonic=time.monotonic(),
                observed_at_utc_iso=base.observed_at_utc_iso,
                connectivity=base.connectivity,
                correlation_id=correlation_id,
            )
        missing = MarketPriceField(MarketPriceKind.LAST, None, False, self.default_connectivity)
        return MarketPriceSnapshot(
            symbol=sym,
            source="in_memory",
            last=missing,
            mark=MarketPriceField(MarketPriceKind.MARK, None, False, MarketPriceFreshness.MISSING),
            bid=MarketPriceField(MarketPriceKind.BID, None, False, MarketPriceFreshness.MISSING),
            ask=MarketPriceField(MarketPriceKind.ASK, None, False, MarketPriceFreshness.MISSING),
            exchange_time_ms=None,
            observed_at_monotonic=time.monotonic(),
            observed_at_utc_iso="1970-01-01T00:00:00.000Z",
            connectivity=self.default_connectivity,
            correlation_id=correlation_id,
        )