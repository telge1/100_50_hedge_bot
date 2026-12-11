"""P5A-F operational policy: backfill guards, spool quarantine, onboarding."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from signal_generator.bybit.live.operational_collection import (
    OperationalPolicyError,
    PublicTradeOperationalPolicy,
    assert_on_demand_collector_symbol_allowed,
    assert_public_trade_backfill_symbol_allowed,
    filter_public_trade_backfill_symbols,
)
from signal_generator.bybit.live.public_trade_spool import PublicTradeSpool
from signal_generator.bybit.live.trade_buffer import PublicTradeInsertBuffer
from signal_generator.bybit.live.ws_public_trade import WsPublicTrade
from signal_generator.bybit.public_trades.backfill_manifest import (
    BackfillManifestStore,
)
from signal_generator.bybit.public_trades.backfill_runner import BackfillRunner
from signal_generator.bybit.public_trades.urls import daily_url
from datetime import date


class _FakeRepo:
    def insert_trades(self, trades, *, ingest_timestamp, source):  # noqa: ANN001
        self.last = list(trades)
        return len(trades)

    def insert_trades_skip_existing(self, trades, *, ingest_timestamp, source, chunk_size=5000):  # noqa: ANN001
        n = self.insert_trades(trades, ingest_timestamp=ingest_timestamp, source=source)
        return n, 0

    def physical_and_logical_counts(self, **kwargs):  # noqa: ANN003
        return {
            "physical_rows": 0,
            "logical_unique_rows": 0,
            "final_rows": 0,
            "logical_size_sum": 0,
            "logical_notional_sum": 0,
        }


def _trade(symbol: str, tid: str = "1") -> WsPublicTrade:
    price = Decimal("1")
    size = Decimal("1")
    return WsPublicTrade(
        symbol=symbol,
        trade_id=tid,
        trade_ts=datetime(2026, 9, 4, 12, 0, 0, tzinfo=timezone.utc),
        side="Buy",
        price=price,
        size=size,
        notional=price * size,
        tick_direction="PlusTick",
        is_rpi_trade=0,
    )


def test_pool_centric_blocks_non_btc_backfill_symbol():
    with pytest.raises(OperationalPolicyError, match="DOGEUSDT"):
        assert_public_trade_backfill_symbol_allowed(
            "DOGEUSDT",
            policy=PublicTradeOperationalPolicy.POOL_CENTRIC,
        )


def test_pool_centric_allows_btc_backfill_symbol():
    assert_public_trade_backfill_symbol_allowed(
        "BTCUSDT",
        policy=PublicTradeOperationalPolicy.POOL_CENTRIC,
    )


def test_filter_universe_fail_closed_under_pool_policy():
    with pytest.raises(OperationalPolicyError):
        filter_public_trade_backfill_symbols(
            ["BTCUSDT", "ETHUSDT"],
            policy=PublicTradeOperationalPolicy.POOL_CENTRIC,
        )


def test_backfill_runner_rejects_non_btc_under_pool_policy(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "signal_generator.bybit.public_trades.downloader.disk_free_bytes",
        lambda _p: 500 * 1024**3,
    )
    store = BackfillManifestStore(tmp_path / "m.csv")
    row = store.ensure(
        "DOGEUSDT", "2026-08-10", daily_url("DOGEUSDT", date(2026, 8, 10))
    )
    runner = BackfillRunner(
        cache_dir=tmp_path / "cache",
        manifest=store,
        repo=_FakeRepo(),
        public_trade_policy=PublicTradeOperationalPolicy.POOL_CENTRIC,
    )
    with pytest.raises(OperationalPolicyError):
        runner.process_file(row)


def test_on_demand_symbol_rejected_outside_frozen_eight():
    with pytest.raises(OperationalPolicyError):
        assert_on_demand_collector_symbol_allowed(
            "ETHUSDT",
            allowed_candle_symbols=frozenset({"BTCUSDT", "DOGEUSDT"}),
            enforce=True,
        )


@pytest.mark.asyncio
async def test_spool_replay_quarantines_legacy_and_inserts_btc(tmp_path: Path):
    repo = _FakeRepo()
    spool_root = tmp_path / "spool"
    buf = PublicTradeInsertBuffer(
        repo,
        persist_symbols=frozenset({"BTCUSDT"}),
        spool_dir=spool_root,
    )
    assert buf._spool is not None
    seq = buf._spool.append_trades(
        [_trade("DOGEUSDT", "d1"), _trade("BTCUSDT", "b1")]
    )
    batch = next(buf._spool.iter_unacked())
    await buf._flush_with_retry(batch.trades, spool_seq=seq)
    assert len(repo.last) == 1
    assert repo.last[0].symbol == "BTCUSDT"
    assert buf.metrics.spool_legacy_quarantined_rows == 1
    assert list(buf._spool.iter_unacked()) == []
    qdir = spool_root / "legacy_policy_quarantine"
    assert any(qdir.glob("legacy_batch_*.json"))