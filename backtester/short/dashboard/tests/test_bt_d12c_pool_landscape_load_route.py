"""BT-D12C: pool landscape must not fall through to stoch /load."""

from __future__ import annotations

import os


def test_pool_landscape_bt_d12_workspace_helper():
    spread_dash = "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard"
    os.environ["POOLS_OB_DELTA_BOT_ROOT"] = "/home/telgenbuescher/projects/pools+ob+delta_bot"
    import sys

    if spread_dash not in sys.path:
        sys.path.insert(0, spread_dash)

    from research_charts.api import (  # noqa: WPS433
        POOL_LANDSCAPE_BT_D7_STRATEGY_ID,
        _bt_d12_latest_workspace_response,
    )

    assert POOL_LANDSCAPE_BT_D7_STRATEGY_ID == "pool_landscape_v1_candidate_bt_d7"
    snap = _bt_d12_latest_workspace_response("DOGEUSDT", visible=True)
    assert isinstance(snap, dict)
    assert snap.get("backtester", {}).get("source") == "bt_d12_latest_result_v1"
    assert snap.get("bt_d7_short_research", {}).get("loaded_positions") == 3
    assert snap.get("bt_d7_short_research", {}).get("loaded_aux") == 0
    assert snap.get("backtester", {}).get("summary", {}).get("signal_count") == 3
    assert snap.get("backtester", {}).get("summary", {}).get("filled_trade_count") == 0


def test_load_api_routes_pool_landscape_in_source():
    api_path = (
        "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/api.py"
    )
    text = open(api_path, encoding="utf-8").read()
    assert "POOL_LANDSCAPE_BT_D7_STRATEGY_ID" in text
    assert "_bt_d12_latest_workspace_response" in text
    assert "if strategy_id in (POOL_LANDSCAPE_BT_D7_STRATEGY_ID,):" in text
