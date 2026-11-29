"""MC3A multi-coin 5m PD1 scope isolation."""

from __future__ import annotations

import pytest

from research_charts.historical_lmv2_pd_contract_v1 import (
    ALLOWED_VIEWER_SCOPES,
    HISTORICAL_TIMEFRAME,
    resolve_historical_pd_config,
    resolve_viewer_historical_scope,
)
from research_charts.multicoin_pd1_scope_v1 import (
    DOGE_PROTECTED_5M_PD1_LINE,
    MC3A_TARGET_SYMBOLS,
    assert_pipeline_line_matches_symbol,
    assert_safe_write_target,
    multicoin_pd1_registry_export,
    resolve_multicoin_pd1_scope,
)


def test_allowed_viewer_scopes_importable_and_includes_5m_pd1():
    assert ("5m", 1) in ALLOWED_VIEWER_SCOPES
    assert resolve_viewer_historical_scope(timeframe="5m", pool_detail=1).pipeline_line_id.endswith(
        "_5mpd1_v1"
    )


def test_doge_default_contract_still_15m():
    cfg = resolve_historical_pd_config(1)
    assert cfg.timeframe == HISTORICAL_TIMEFRAME
    assert cfg.pipeline_line_id.endswith("_15mpd1_v1")


def test_doge_5m_contract_matches_protected_line():
    cfg = resolve_historical_pd_config(1, timeframe="5m")
    assert cfg.pipeline_line_id == DOGE_PROTECTED_5M_PD1_LINE


def test_multicoin_line_ids_unique():
    reg = multicoin_pd1_registry_export()
    lines = [v["pipeline_line_id"] for v in reg["symbols"].values()]
    assert len(lines) == len(set(lines))


@pytest.mark.parametrize("symbol", MC3A_TARGET_SYMBOLS)
def test_target_symbol_lines_isolated(symbol: str):
    scope = resolve_multicoin_pd1_scope(symbol)
    assert scope.symbol == symbol
    assert scope.timeframe == "5m"
    assert scope.pipeline_line_id != DOGE_PROTECTED_5M_PD1_LINE
    assert scope.origin_namespace.startswith(f"{symbol}:")
    assert_pipeline_line_matches_symbol(symbol, scope.pipeline_line_id)
    assert_safe_write_target(symbol, scope.pipeline_line_id)


def test_refuse_doge_line_for_alt_symbol():
    with pytest.raises(PermissionError):
        assert_safe_write_target("SOLUSDT", DOGE_PROTECTED_5M_PD1_LINE)


def test_refuse_doge_production_write_without_flag():
    with pytest.raises(PermissionError):
        assert_safe_write_target("DOGEUSDT", DOGE_PROTECTED_5M_PD1_LINE)
