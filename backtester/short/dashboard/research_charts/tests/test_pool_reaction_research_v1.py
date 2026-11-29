"""Synthetic tests for pool touch episode detection."""

from datetime import datetime, timezone

from research_charts.liquidity_context_engine_v1 import candle_touches_pool
from research_charts.pool_reaction_research_v1 import measure_reaction


def test_candle_touch():
    assert candle_touches_pool(0.084, 0.085, 0.083, 0.0845)


def test_measure_reaction_rebound():
    t0 = datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc)
    m1 = {}
    for i in range(5):
        ts = t0.replace(minute=t0.minute + i) if i else t0
        ts = t0 + __import__("datetime").timedelta(minutes=i)
        m1[ts] = {"low": 0.083 - i * 0.0001, "high": 0.084, "close": 0.0835}
    out = measure_reaction(m1, t0, 0.084)
    assert "mfe_pct_15m" in out
