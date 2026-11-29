"""P5A: dynamic DOGE 5m PD1 chart bounds follow validated publish SSOT."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

_DASH = Path(__file__).resolve().parents[2]
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

from research_charts.historical_lmv2_pd_contract_v1 import resolve_historical_pd_config
from research_charts.historical_pool_state_v1 import (
    HistoricalPoolStateError,
    STATIC_TIMELINE_IMPORT_TO_NOMINAL,
    doge_5m_pd1_viewer_bounds,
    validated_doge_5m_pd1_publish_high_water,
    viewer_timeline_import_bounds,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.published_reader import (
    PublishedActiveReader,
)


def test_live_publish_advances_chart_high_water():
    pd = resolve_historical_pd_config(1, timeframe="5m")
    reader = PublishedActiveReader()
    published = reader.list_published_closes(pd.pipeline_line_id, config_hash=pd.config_hash)
    hi = validated_doge_5m_pd1_publish_high_water(
        published, pipeline_line_id=pd.pipeline_line_id, config_hash=pd.config_hash, reader=reader
    )
    assert hi > STATIC_TIMELINE_IMPORT_TO_NOMINAL
    bounds = doge_5m_pd1_viewer_bounds(reader=reader)
    assert bounds["data_available_to"].startswith(hi.strftime("%Y-%m-%dT%H:%M:"))


def test_fail_closed_when_tail_not_validated():
    pd = resolve_historical_pd_config(1, timeframe="5m")
    fake = [
        datetime(2026, 11, 12, 10, 50, tzinfo=timezone.utc),
        datetime(2026, 11, 12, 10, 55, tzinfo=timezone.utc),
    ]
    reader = MagicMock()
    reader.load_published.side_effect = RuntimeError("incomplete")
    try:
        validated_doge_5m_pd1_publish_high_water(
            fake,
            pipeline_line_id=pd.pipeline_line_id,
            config_hash=pd.config_hash,
            reader=reader,
        )
        assert False, "expected fail-closed"
    except HistoricalPoolStateError as exc:
        assert exc.code == "INCOMPLETE_PUBLISH_TAIL"


def test_15m_bounds_unchanged():
    pd = resolve_historical_pd_config(1, timeframe="15m")
    reader = PublishedActiveReader()
    published = reader.list_published_closes(pd.pipeline_line_id, config_hash=pd.config_hash)
    _, hi = viewer_timeline_import_bounds(
        published, timeframe="15m", pool_detail=1, symbol="DOGEUSDT"
    )
    assert hi <= STATIC_TIMELINE_IMPORT_TO_NOMINAL
