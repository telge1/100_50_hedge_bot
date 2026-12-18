"""Adapter: reuse existing REST ticker transport (no duplicate market WS)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from hlm.exchange.bybit.rest.transport import ReadonlyBybitRestTransport, TransportEnvelope
from hlm.observability import ComponentId, log_decision

from .models import MarketPriceField, MarketPriceFreshness, MarketPriceKind, MarketPriceSnapshot
from .normalize import extract_exchange_time_ms, normalize_linear_ticker_row


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _ticker_row_from_envelope(env: TransportEnvelope) -> dict[str, Any] | None:
    if not env.ok:
        return None
    payload = env.payload
    if isinstance(payload, dict) and payload.get("lastPrice") is not None:
        return payload
    if isinstance(payload, dict) and payload.get("retCode") == 0:
        lst = (payload.get("result") or {}).get("list") or []
        if lst and isinstance(lst[0], dict):
            return lst[0]
    return None


@dataclass
class RestTickerPublicMarketPriceAdapter:
    """Implements ``PublicMarketPricePort`` via ``fetch_linear_ticker_last_price`` envelope."""

    transport: ReadonlyBybitRestTransport
    disconnected: bool = False

    def read_snapshot(self, symbol: str, *, correlation_id: str | None = None) -> MarketPriceSnapshot:
        sym = symbol.strip().upper()
        started = time.monotonic()
        utc = _utc_now_iso()
        if self.disconnected:
            disc = MarketPriceField(MarketPriceKind.LAST, None, False, MarketPriceFreshness.DISCONNECTED)
            snap = MarketPriceSnapshot(
                symbol=sym,
                source="rest_ticker_disconnected",
                last=disc,
                mark=MarketPriceField(MarketPriceKind.MARK, None, False, MarketPriceFreshness.DISCONNECTED),
                bid=MarketPriceField(MarketPriceKind.BID, None, False, MarketPriceFreshness.DISCONNECTED),
                ask=MarketPriceField(MarketPriceKind.ASK, None, False, MarketPriceFreshness.DISCONNECTED),
                exchange_time_ms=None,
                observed_at_monotonic=started,
                observed_at_utc_iso=utc,
                connectivity=MarketPriceFreshness.DISCONNECTED,
                correlation_id=correlation_id,
            )
            self._log(sym, snap, duration_ms=0.0)
            return snap

        env = self.transport.fetch_linear_ticker_last_price(sym)
        row = _ticker_row_from_envelope(env)
        if row is None:
            snap = MarketPriceSnapshot(
                symbol=sym,
                source=env.source or "rest_ticker",
                last=MarketPriceField(MarketPriceKind.LAST, None, False, MarketPriceFreshness.MALFORMED),
                mark=MarketPriceField(MarketPriceKind.MARK, None, False, MarketPriceFreshness.MISSING),
                bid=MarketPriceField(MarketPriceKind.BID, None, False, MarketPriceFreshness.MISSING),
                ask=MarketPriceField(MarketPriceKind.ASK, None, False, MarketPriceFreshness.MISSING),
                exchange_time_ms=None,
                observed_at_monotonic=started,
                observed_at_utc_iso=utc,
                connectivity=MarketPriceFreshness.MALFORMED,
                correlation_id=correlation_id,
            )
            self._log(sym, snap, duration_ms=(time.monotonic() - started) * 1000.0)
            return snap

        fields = normalize_linear_ticker_row(row)
        exchange_ms = extract_exchange_time_ms(row)
        connectivity = MarketPriceFreshness.FRESH
        if fields[MarketPriceKind.LAST].freshness not in (
            MarketPriceFreshness.FRESH,
            MarketPriceFreshness.MISSING,
        ):
            connectivity = fields[MarketPriceKind.LAST].freshness

        snap = MarketPriceSnapshot(
            symbol=sym,
            source=env.source or "bybit_linear_ticker_rest",
            last=fields[MarketPriceKind.LAST],
            mark=fields[MarketPriceKind.MARK],
            bid=fields[MarketPriceKind.BID],
            ask=fields[MarketPriceKind.ASK],
            exchange_time_ms=exchange_ms,
            observed_at_monotonic=started,
            observed_at_utc_iso=utc,
            connectivity=connectivity,
            correlation_id=correlation_id,
        )
        duration = (time.monotonic() - started) * 1000.0
        self._log(sym, snap, duration_ms=duration)
        return snap

    def _log(self, symbol: str, snap: MarketPriceSnapshot, *, duration_ms: float) -> None:
        log_decision(
            ComponentId.WEBSOCKET_PUBLIC,
            event_name="public_market_price_snapshot",
            message="public market price snapshot read",
            decision=snap.connectivity.value,
            inputs={
                "symbol": symbol,
                "correlation_id": snap.correlation_id,
                "source": snap.source,
            },
            result={
                "last": snap.last.freshness.value,
                "mark": snap.mark.freshness.value,
                "bid": snap.bid.freshness.value,
                "ask": snap.ask.freshness.value,
                "exchange_time_ms": snap.exchange_time_ms,
                "observed_at_utc_iso": snap.observed_at_utc_iso,
            },
            duration_ms=duration_ms,
        )