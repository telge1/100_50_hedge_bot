"""MC3C viewer symbol + line selection."""

from __future__ import annotations

import pytest

from research_charts.historical_pool_state_v1 import HistoricalPoolStateError
from research_charts.viewer_scope_v1 import resolve_landscape_viewer_config
from pd1_landscape_viewer_v1.historical_window_v1 import landscape_capabilities
from research_charts.mc3c_sol_pilot_scope_v1 import MC3C_CONTINUOUS_LINE


def test_resolve_sol_registry_line():
    cfg = resolve_landscape_viewer_config(symbol="SOLUSDT", timeframe="5m", pool_detail=1)
    assert cfg.symbol == "SOLUSDT"
    assert cfg.pipeline_line_id.endswith("_5mpd1_v1")


def test_explicit_pilot_line():
    cfg = resolve_landscape_viewer_config(
        symbol="SOLUSDT",
        timeframe="5m",
        pool_detail=1,
        pipeline_line_id=MC3C_CONTINUOUS_LINE,
    )
    assert cfg.pipeline_line_id == MC3C_CONTINUOUS_LINE


def test_no_silent_doge_for_sol_capabilities():
    cfg = resolve_landscape_viewer_config(
        symbol="SOLUSDT", timeframe="5m", pool_detail=1, pipeline_line_id=MC3C_CONTINUOUS_LINE
    )
    assert cfg.symbol == "SOLUSDT"
    assert cfg.pipeline_line_id == MC3C_CONTINUOUS_LINE
    assert cfg.timeframe == "5m"


def test_multicoin_prep_symbols_in_registry():
    for sym in ("BNBUSDT", "XRPUSDT", "LINKUSDT", "XAUUSDT"):
        cfg = resolve_landscape_viewer_config(symbol=sym, timeframe="5m", pool_detail=1)
        assert cfg.symbol == sym


def test_invalid_scope_rejected():
    with pytest.raises(HistoricalPoolStateError):
        resolve_landscape_viewer_config(symbol="SOLUSDT", timeframe="4h", pool_detail=1)
