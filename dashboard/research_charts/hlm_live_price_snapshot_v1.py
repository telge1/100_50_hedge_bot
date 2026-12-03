"""Canonical live Last/Mark prices for HLM trigger guards (read-only)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import fetch_linear_last_price_public

# Preview / prepare-only (no exchange write)
PREVIEW_LAST_PRICE_MAX_AGE_SEC = 30.0
# REAL Cancel/Replace — fresh Last before cancel and immediately before replace
REAL_CR_LAST_PRICE_MAX_AGE_SEC = 2.0


@dataclass
class LivePriceSnapshot:
    symbol: str
    last_price: Decimal | None
    mark_price: Decimal | None
    source: str
    fetched_at: float
    max_age_sec: float = 30.0

    @property
    def age_sec(self) -> float:
        return max(0.0, time.time() - self.fetched_at)

    def fresh_last_price(self) -> Decimal | None:
        if self.last_price is None:
            return None
        if self.age_sec > self.max_age_sec:
            return None
        return self.last_price

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "last_price": format(self.last_price, "f") if self.last_price is not None else None,
            "mark_price": format(self.mark_price, "f") if self.mark_price is not None else None,
            "source": self.source,
            "age_sec": round(self.age_sec, 3),
            "max_age_sec": self.max_age_sec,
        }


def fetch_live_price_snapshot(
    symbol: str,
    *,
    order_manager: Any | None = None,
    max_age_sec: float = PREVIEW_LAST_PRICE_MAX_AGE_SEC,
) -> LivePriceSnapshot:
    sym = symbol.upper()
    now = time.time()
    last: Decimal | None = None
    mark: Decimal | None = None
    source = "public_ticker"
    if order_manager is not None:
        try:
            lp = order_manager.fetch_last_price(sym, category="linear")
            if lp is not None and float(lp) > 0:
                last = Decimal(str(lp))
                source = "bybit_om_last"
        except Exception:
            pass
        try:
            mp = order_manager.fetch_mark_price(sym, category="linear")
            if mp is not None and float(mp) > 0:
                mark = Decimal(str(mp))
        except Exception:
            pass
    if last is None:
        last = fetch_linear_last_price_public(sym)
        if last is not None:
            source = "public_ticker"
    return LivePriceSnapshot(
        symbol=sym,
        last_price=last,
        mark_price=mark,
        source=source,
        fetched_at=now,
        max_age_sec=max_age_sec,
    )


def fetch_live_price_for_real_cr(symbol: str, *, order_manager: Any | None = None) -> LivePriceSnapshot:
    """Always refetch; enforce REAL CR max age on the returned snapshot."""
    return fetch_live_price_snapshot(
        symbol,
        order_manager=order_manager,
        max_age_sec=REAL_CR_LAST_PRICE_MAX_AGE_SEC,
    )