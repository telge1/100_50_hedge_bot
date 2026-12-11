"""P5A pool-centric collector universe: 8 candles, BTC-only public trades."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from signal_generator.bybit.live.candle_universe import (
    CollectorSymbolSets,
    load_universe_document,
    resolve_collector_symbol_sets,
)
from signal_generator.bybit.live.operational_collection import (
    DEFAULT_BTC_PUBLIC_TRADE_PATH,
    DEFAULT_POOL_OPERATIONAL_CANDLE_PATH,
    POOL_MAIN_CANDLE_EIGHT,
    POOL_PROTECTED_SYMBOLS,
)
from signal_generator.bybit.live.trade_buffer import PublicTradeInsertBuffer
from signal_generator.bybit.live.ws_public_trade import WsPublicTrade

ROOT = Path(__file__).resolve().parents[2]
GOLD_51 = ROOT / "config" / "universe_tradeable_51.json"


def _resolve_pool_operational(*, demand: list[str] | None = None) -> CollectorSymbolSets:
    candle_doc = load_universe_document(DEFAULT_POOL_OPERATIONAL_CANDLE_PATH)
    btc = load_universe_document(DEFAULT_BTC_PUBLIC_TRADE_PATH)
    return resolve_collector_symbol_sets(
        universe_symbols=candle_doc.symbols,
        demand_symbols=demand or [],
        enable_public_trades=True,
        public_trade_subscribe_symbols=btc.symbols,
        public_trade_persist_symbols=btc.symbols,
        candle_universe_metadata=candle_doc.metadata,
        candle_universe_path=DEFAULT_POOL_OPERATIONAL_CANDLE_PATH,
        enforce_operational_allowlist=True,
    )


def test_pool_main_candle_eight_config_matches_operator_universe():
    doc = load_universe_document(DEFAULT_POOL_OPERATIONAL_CANDLE_PATH)
    assert frozenset(doc.symbols) == POOL_MAIN_CANDLE_EIGHT
    assert "QNTUSDT" not in doc.symbols
    assert "XAUUSDT" not in doc.symbols
    assert POOL_MAIN_CANDLE_EIGHT.issubset(POOL_PROTECTED_SYMBOLS)


def test_btc_public_trade_config_is_single_symbol():
    doc = load_universe_document(DEFAULT_BTC_PUBLIC_TRADE_PATH)
    assert doc.symbols == ("BTCUSDT",)


def test_resolve_pool_operational_sets_exactly_eight_one_one():
    sets = _resolve_pool_operational()
    assert len(sets.candle_symbols) == 8
    assert frozenset(sets.candle_symbols) == POOL_MAIN_CANDLE_EIGHT
    assert sets.public_trade_symbols == ("BTCUSDT",)
    assert sets.public_trade_persist_symbols == ("BTCUSDT",)


def test_pool_operational_rejects_demand_expansion():
    candle_doc = load_universe_document(DEFAULT_POOL_OPERATIONAL_CANDLE_PATH)
    btc = load_universe_document(DEFAULT_BTC_PUBLIC_TRADE_PATH)
    with pytest.raises(ValueError, match="cannot expand"):
        resolve_collector_symbol_sets(
            universe_symbols=candle_doc.symbols,
            demand_symbols=["XAUUSDT"],
            enable_public_trades=True,
            public_trade_subscribe_symbols=btc.symbols,
            public_trade_persist_symbols=btc.symbols,
            candle_universe_metadata=candle_doc.metadata,
            enforce_operational_allowlist=True,
        )


def test_pool_operational_requires_explicit_btc_public_trade_files():
    candle_doc = load_universe_document(DEFAULT_POOL_OPERATIONAL_CANDLE_PATH)
    with pytest.raises(ValueError, match="public-trade-subscribe-universe"):
        resolve_collector_symbol_sets(
            universe_symbols=candle_doc.symbols,
            demand_symbols=[],
            enable_public_trades=True,
            candle_universe_metadata=candle_doc.metadata,
            enforce_operational_allowlist=True,
        )


def test_legacy_gold_51_public_trades_unchanged_when_not_enforcing():
    from signal_generator.bybit.live.candle_universe import load_universe_symbols

    universe = load_universe_symbols(GOLD_51)
    sets = resolve_collector_symbol_sets(
        universe_symbols=universe,
        demand_symbols=["XAUUSDT"],
        enable_public_trades=True,
        enforce_operational_allowlist=False,
    )
    assert len(sets.public_trade_symbols) == 51
    assert sets.public_trade_persist_symbols == sets.public_trade_symbols


def _trade(symbol: str, i: int = 1) -> WsPublicTrade:
    price = Decimal("1")
    size = Decimal("1")
    return WsPublicTrade(
        symbol=symbol,
        trade_id=f"t-{symbol}-{i}",
        trade_ts=datetime(2026, 9, 4, 12, 0, 0, tzinfo=timezone.utc),
        side="Buy",
        price=price,
        size=size,
        notional=price * size,
        tick_direction="PlusTick",
        is_rpi_trade=0,
    )


class _FakeRepo:
    def insert_trades(self, trades, *, ingest_timestamp, source):  # noqa: ANN001
        self.last = list(trades)
        return len(trades)


@pytest.mark.asyncio
async def test_trade_buffer_skips_non_btc_persist_intentionally():
    repo = _FakeRepo()
    buf = PublicTradeInsertBuffer(repo, persist_symbols=frozenset({"BTCUSDT"}))
    buf.enqueue(_trade("DOGEUSDT"))
    buf.enqueue(_trade("BTCUSDT"))
    assert buf.metrics.rows_received == 2
    assert buf.metrics.rows_persist_skipped_intentional == 1
    assert buf._queue.qsize() == 1


@pytest.mark.asyncio
async def test_trade_buffer_flush_filters_spool_legacy_symbols():
    repo = _FakeRepo()
    buf = PublicTradeInsertBuffer(repo, persist_symbols=frozenset({"BTCUSDT"}))
    batch = [_trade("ETHUSDT"), _trade("BTCUSDT", 2)]
    await buf._flush(batch)
    assert len(repo.last) == 1
    assert repo.last[0].symbol == "BTCUSDT"
    assert buf.metrics.rows_persist_skipped_intentional == 1