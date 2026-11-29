"""BT-D12D: planned short position boxes from latest_result."""

from __future__ import annotations

import os
import sys

import pytest

SPREAD_DASH = "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard"


@pytest.fixture(autouse=True)
def _env():
    os.environ["POOLS_OB_DELTA_BOT_ROOT"] = "/home/telgenbuescher/projects/pools+ob+delta_bot"
    if SPREAD_DASH not in sys.path:
        sys.path.insert(0, SPREAD_DASH)


def test_bt_d9_latest_three_planned_short_boxes():
    from research_charts.bt_d12_latest_backtester import load_latest_result
    from research_charts.bt_d7_short_research_backtester import build_drawing_specs

    _doc, bundle, summary, errs = load_latest_result(symbol="DOGEUSDT")
    assert not errs
    positions, hlines, markers = build_drawing_specs(bundle)
    assert summary.get("filled_trade_count") == 0
    assert len(positions) == 3
    assert hlines == []
    assert markers == []

    expected_entries = [0.083678, 0.086810, 0.085930]
    got_entries = sorted(round(p["entry"], 6) for p in positions)
    assert got_entries == sorted(expected_entries)

    for p in positions:
        assert p["drawing_type"] == "short_position"
        assert p["stop"] > p["entry"] > p["target"]
        meta = p.get("metadata") or {}
        assert meta.get("plan_only") is True
        assert "UNFILLED" in str(meta.get("status_label") or "")
        assert p["start"] < p["end"]
