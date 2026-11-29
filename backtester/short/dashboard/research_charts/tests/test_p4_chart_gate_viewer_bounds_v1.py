"""P4-CHART-GATE: DOGE 5m viewer bounds include P4-HIST publish through validated cutoff."""

from __future__ import annotations

import sys
from pathlib import Path

_DASH = Path(__file__).resolve().parents[1]
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

from research_charts.historical_lmv2_pd_contract_v1 import resolve_historical_pd_config
from research_charts.historical_pool_state_v1 import (
    STATIC_TIMELINE_IMPORT_TO_NOMINAL,
    validated_doge_5m_pd1_publish_high_water,
    viewer_timeline_import_bounds,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.published_reader import (
    PublishedActiveReader,
)
from research_charts.live_micro_lld_v2_ch_test.identity import build_live_micro_lld_v2_config, config_hash


def test_5m_bounds_extend_past_sep_nominal():
    pd = resolve_historical_pd_config(1, timeframe="5m")
    reader = PublishedActiveReader()
    published = reader.list_published_closes(pd.pipeline_line_id, config_hash=pd.config_hash)
    lo, hi = viewer_timeline_import_bounds(
        published, timeframe="5m", pool_detail=1, symbol="DOGEUSDT"
    )
    assert hi > STATIC_TIMELINE_IMPORT_TO_NOMINAL
    expected = validated_doge_5m_pd1_publish_high_water(
        published, pipeline_line_id=pd.pipeline_line_id, config_hash=pd.config_hash, reader=reader
    )
    assert hi == expected


def test_15m_bounds_unchanged():
    pd = resolve_historical_pd_config(1, timeframe="15m")
    reader = PublishedActiveReader()
    published = reader.list_published_closes(pd.pipeline_line_id, config_hash=pd.config_hash)
    lo, hi = viewer_timeline_import_bounds(
        published, timeframe="15m", pool_detail=1, symbol="DOGEUSDT"
    )
    assert hi <= STATIC_TIMELINE_IMPORT_TO_NOMINAL
