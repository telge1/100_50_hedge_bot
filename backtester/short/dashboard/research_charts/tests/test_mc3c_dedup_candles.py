"""MC3C — 1m FINAL dedup + strict 5m aggregation smoke."""

from __future__ import annotations

from datetime import datetime, timezone

from research_charts.clickhouse_config import load_clickhouse_config
from research_charts.clickhouse_source import ClickHouseResearchCandleSource
from research_charts.trp_import import load_trp


def test_ch_loader_uses_final_and_strict_5m():
    cfg = load_clickhouse_config()
    src = ClickHouseResearchCandleSource(cfg)
    start = datetime(2026, 11, 10, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 11, 10, 2, 0, tzinfo=timezone.utc)
    c1m = src.get_1m_candles("SOLUSDT", start=start, end=end)
    assert len(c1m) >= 100
    times = [c.unix_seconds for c in c1m]
    assert len(times) == len(set(times))
    trp = load_trp()
    agg = trp["aggregate"](c1m, "5m", strict_complete_buckets=True)
    assert len(agg) >= 20


def test_service_load_candles_strict_flag():
    from research_charts import service

    start = int(datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc).timestamp())
    end = int(datetime(2026, 5, 1, 6, 0, tzinfo=timezone.utc).timestamp())
    packed = service.load_candles("SOLUSDT", "5m", start=start, end=end)
    assert packed.get("strict_complete_buckets") is True
    assert packed.get("aggregation") == "trp_aggregate_strict"
