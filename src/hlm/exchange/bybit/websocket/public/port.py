"""Read-only public market price port (no socket ownership)."""

from __future__ import annotations

from typing import Protocol

from .models import MarketPriceSnapshot


class PublicMarketPricePort(Protocol):
    """Narrow read API for trading/chart consumers — direction-agnostic."""

    def read_snapshot(self, symbol: str, *, correlation_id: str | None = None) -> MarketPriceSnapshot:
        """Return latest known public prices for symbol."""