"""Best bid/ask for limit amend immediate-execution checks (read-only)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .hlm_live_price_snapshot_v1 import REAL_CR_LAST_PRICE_MAX_AGE_SEC

LIMIT_AMEND_QUOTE_MAX_AGE_SEC = REAL_CR_LAST_PRICE_MAX_AGE_SEC


@dataclass
class LimitAmendQuoteSnapshot:
    symbol: str
    best_bid: Decimal | None
    best_ask: Decimal | None
    last_price: Decimal | None
    source: str
    fetched_at: float
    max_age_sec: float = LIMIT_AMEND_QUOTE_MAX_AGE_SEC

    @property
    def age_sec(self) -> float:
        return max(0.0, time.time() - self.fetched_at)

    def fresh_bid_ask(self) -> tuple[Decimal | None, Decimal | None]:
        if self.age_sec > self.max_age_sec:
            return None, None
        return self.best_bid, self.best_ask

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "best_bid": format(self.best_bid, "f") if self.best_bid is not None else None,
            "best_ask": format(self.best_ask, "f") if self.best_ask is not None else None,
            "last_price": format(self.last_price, "f") if self.last_price is not None else None,
            "source": self.source,
            "age_sec": round(self.age_sec, 3),
            "max_age_sec": self.max_age_sec,
        }


def _parse_ticker_row(row: dict[str, Any]) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    def _dec(key: str) -> Decimal | None:
        raw = row.get(key)
        if raw in (None, ""):
            return None
        try:
            v = Decimal(str(raw))
            return v if v > 0 else None
        except Exception:
            return None

    bid = _dec("bid1Price") or _dec("bestBidPrice")
    ask = _dec("ask1Price") or _dec("bestAskPrice")
    last = _dec("lastPrice")
    return bid, ask, last


def fetch_limit_amend_quote_snapshot(
    symbol: str,
    *,
    order_manager: Any | None = None,
    max_age_sec: float = LIMIT_AMEND_QUOTE_MAX_AGE_SEC,
) -> LimitAmendQuoteSnapshot:
    sym = str(symbol or "").strip().upper()
    now = time.time()
    bid = ask = last = None
    source = "public_ticker"
    if order_manager is not None:
        try:
            data = order_manager._get("/v5/market/tickers", {"symbol": sym, "category": "linear"})
            lst = (data.get("result") or {}).get("list") or [] if isinstance(data, dict) else []
            if lst:
                bid, ask, last = _parse_ticker_row(lst[0])
                source = "bybit_om_ticker"
        except Exception:
            pass
        if ask is None:
            try:
                fa = order_manager.fetch_best_ask(sym, category="linear")
                if fa is not None and float(fa) > 0:
                    ask = Decimal(str(fa))
            except Exception:
                pass
    if bid is None and ask is None:
        try:
            import requests

            resp = requests.get(
                "https://api.bybit.com/v5/market/tickers",
                params={"category": "linear", "symbol": sym},
                timeout=(2, 8),
            )
            data = resp.json()
            if data.get("retCode") == 0:
                lst = (data.get("result") or {}).get("list") or []
                if lst:
                    bid, ask, last = _parse_ticker_row(lst[0])
                    source = "public_ticker"
        except Exception:
            pass
    return LimitAmendQuoteSnapshot(
        symbol=sym,
        best_bid=bid,
        best_ask=ask,
        last_price=last,
        source=source,
        fetched_at=now,
        max_age_sec=max_age_sec,
    )


def assess_limit_amend_immediate_execution(
    *,
    side: str,
    rounded_price: Decimal,
    quotes: LimitAmendQuoteSnapshot,
) -> dict[str, Any]:
    """Buy/Sell limit amend vs best ask/bid. Hedge trigger_direction unchanged elsewhere."""
    bid, ask = quotes.fresh_bid_ask()
    if bid is None or ask is None:
        return {
            "ok": False,
            "blocked": True,
            "reason": "stale_or_missing_bid_ask",
            "quote_snapshot": quotes.to_dict(),
        }
    side_l = str(side or "").strip().lower()
    if side_l == "buy":
        if rounded_price >= ask:
            return {
                "ok": False,
                "blocked": True,
                "reason": "limit_would_execute_immediately",
                "confirm_required": True,
                "immediate_rule": "buy_limit_gte_best_ask",
                "best_ask": format(ask, "f"),
                "best_bid": format(bid, "f"),
                "quote_snapshot": quotes.to_dict(),
            }
    elif side_l == "sell":
        if rounded_price <= bid:
            return {
                "ok": False,
                "blocked": True,
                "reason": "limit_would_execute_immediately",
                "confirm_required": True,
                "immediate_rule": "sell_limit_lte_best_bid",
                "best_ask": format(ask, "f"),
                "best_bid": format(bid, "f"),
                "quote_snapshot": quotes.to_dict(),
            }
    else:
        return {"ok": False, "blocked": True, "reason": "unsupported_order_side"}
    return {"ok": True, "quote_snapshot": quotes.to_dict()}