"""P4B: load_historical_pool_state_at_close must resolve publish line by timeframe (no 15m fallback)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_DASH = Path(__file__).resolve().parents[1]
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

from research_charts.historical_lmv2_pd_contract_v1 import (
    HISTORICAL_TIMEFRAME,
    resolve_historical_pd_config,
)
from research_charts.historical_pool_state_v1 import (
    HistoricalPoolStateError,
    PIPELINE_LINE_ID,
    load_historical_pool_state_at_close,
)

DOGE_5M_PD1_LINE = "historical_mixed_frozen_doge_apr_sep_2026_v1_5mpd1_v1"
DOGE_15M_PD1_LINE = "historical_mixed_frozen_doge_apr_sep_2026_v1_15mpd1_v1"


def test_resolve_5m_request_uses_5m_line():
    cfg = resolve_historical_pd_config(1, timeframe="5m")
    assert cfg.timeframe == "5m"
    assert cfg.pipeline_line_id == DOGE_5M_PD1_LINE


def test_resolve_15m_request_uses_15m_line():
    cfg = resolve_historical_pd_config(1, timeframe="15m")
    assert cfg.timeframe == "15m"
    assert cfg.pipeline_line_id == DOGE_15M_PD1_LINE


def test_5m_line_is_not_15m_substitution():
    cfg5 = resolve_historical_pd_config(1, timeframe="5m")
    cfg15 = resolve_historical_pd_config(1, timeframe="15m")
    assert cfg5.pipeline_line_id != cfg15.pipeline_line_id


def test_missing_pool_detail_fails_closed():
    with pytest.raises(HistoricalPoolStateError) as exc:
        resolve_historical_pd_config(99, timeframe="5m")
    assert exc.value.code == "INVALID_HISTORICAL_PD"


def test_default_registry_still_15m():
    cfg = resolve_historical_pd_config(1)
    assert cfg.timeframe == HISTORICAL_TIMEFRAME
    assert cfg.pipeline_line_id == DOGE_15M_PD1_LINE


def test_default_pilot_close_still_15m_pd10_line():
    st = load_historical_pool_state_at_close(
        "2026-08-01T04:45:00Z",
        include_remaining=False,
    )
    assert st.pipeline_line_id == PIPELINE_LINE_ID
    assert st.timeframe == "15m"


@pytest.mark.integration
def test_load_at_close_5m_pd1_uses_publish_line():
    st = load_historical_pool_state_at_close(
        "2026-09-30T12:00:00Z",
        timeframe="5m",
        pool_detail=1,
        include_remaining=False,
    )
    assert st.pipeline_line_id == DOGE_5M_PD1_LINE
    assert st.timeframe == "5m"
    assert st.pool_detail == 1
    assert len(st.active_members) > 0
