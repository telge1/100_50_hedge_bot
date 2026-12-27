"""MC8E — BTCUSDT in multicoin 5m PD1 viewer registry."""

from __future__ import annotations

from research_charts.multicoin_pd1_scope_v1 import (
    MC5E_5M_PD1_VIEWER_SYMBOLS,
    MC8A_BTC_FULL_LINE,
    resolve_multicoin_pd1_scope,
)


def test_mc8e_allowlist_includes_btc():
    assert "BTCUSDT" in MC5E_5M_PD1_VIEWER_SYMBOLS


def test_btc_pipeline_line():
    btc = resolve_multicoin_pd1_scope("BTCUSDT")
    assert btc.pipeline_line_id == MC8A_BTC_FULL_LINE
    assert btc.symbol == "BTCUSDT"