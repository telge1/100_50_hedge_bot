"""Phase 2b.7 — public market price interface."""

from __future__ import annotations

from decimal import Decimal

import pytest

from hlm.exchange.bybit.rest import FakeBybitRestTransport, TransportEnvelope
from hlm.exchange.bybit.websocket.public import (
    InMemoryPublicMarketPricePort,
    MarketPriceFreshness,
    MarketPriceKind,
    RestTickerPublicMarketPriceAdapter,
    normalize_linear_ticker_row,
)

_SYM = "DOGEUSDT"


def test_normalize_keeps_last_and_mark_distinct() -> None:
    fields = normalize_linear_ticker_row(
        {
            "lastPrice": "0.10",
            "markPrice": "0.11",
            "bid1Price": "0.099",
            "ask1Price": "0.101",
        }
    )
    assert fields[MarketPriceKind.LAST].value == Decimal("0.10")
    assert fields[MarketPriceKind.MARK].value == Decimal("0.11")
    assert fields[MarketPriceKind.LAST].value != fields[MarketPriceKind.MARK].value


def test_zero_last_reported_not_fresh() -> None:
    fields = normalize_linear_ticker_row({"lastPrice": "0"})
    assert fields[MarketPriceKind.LAST].freshness == MarketPriceFreshness.ZERO


def test_malformed_last() -> None:
    fields = normalize_linear_ticker_row({"lastPrice": "not-a-number"})
    assert fields[MarketPriceKind.LAST].freshness == MarketPriceFreshness.MALFORMED


def test_rest_adapter_full_ticker_via_fake_transport() -> None:
    row = {
        "lastPrice": "0.10500",
        "markPrice": "0.10450",
        "bid1Price": "0.10490",
        "ask1Price": "0.10510",
        "ts": 1_700_000_000_000,
    }
    transport = FakeBybitRestTransport(
        tickers={
            _SYM: TransportEnvelope(ok=True, payload=row, source="fake_ticker"),
        }
    )
    port = RestTickerPublicMarketPriceAdapter(transport=transport)
    snap = port.read_snapshot(_SYM, correlation_id="mp-test-1")
    assert snap.connectivity == MarketPriceFreshness.FRESH
    assert snap.usable_last == Decimal("0.10500")
    assert snap.mark.value == Decimal("0.10450")
    assert snap.bid.value == Decimal("0.10490")
    assert snap.ask.value == Decimal("0.10510")
    assert snap.exchange_time_ms == 1_700_000_000_000


def test_rest_adapter_transport_failure_malformed() -> None:
    transport = FakeBybitRestTransport(
        tickers={_SYM: TransportEnvelope(ok=False, message="down")},
    )
    snap = RestTickerPublicMarketPriceAdapter(transport=transport).read_snapshot(_SYM)
    assert snap.connectivity == MarketPriceFreshness.MALFORMED


def test_disconnected_adapter() -> None:
    transport = FakeBybitRestTransport(tickers={_SYM: TransportEnvelope(ok=True, payload={"lastPrice": "1"})})
    snap = RestTickerPublicMarketPriceAdapter(transport=transport, disconnected=True).read_snapshot(_SYM)
    assert snap.connectivity == MarketPriceFreshness.DISCONNECTED


def test_in_memory_missing_symbol() -> None:
    port = InMemoryPublicMarketPricePort(default_connectivity=MarketPriceFreshness.MISSING)
    snap = port.read_snapshot(_SYM)
    assert snap.connectivity == MarketPriceFreshness.MISSING
    assert snap.usable_last is None


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_same_port_for_long_and_short_primary(primary_side: str) -> None:
    """Direction-agnostic consumer contract."""
    del primary_side
    transport = FakeBybitRestTransport(
        tickers={_SYM: TransportEnvelope(ok=True, payload={"lastPrice": "0.2", "markPrice": "0.19"})}
    )
    snap = RestTickerPublicMarketPriceAdapter(transport=transport).read_snapshot(_SYM)
    assert snap.usable_last == Decimal("0.2")