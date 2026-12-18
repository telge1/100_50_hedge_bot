"""P6 — REAL bridge plan-only (no Bybit writes)."""

from __future__ import annotations

import pytest

from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_live_p6_real_gate_v1 import assert_p6_exchange_writes_forbidden
from research_charts.hlm_live_real_bridge_v1 import HlmLiveRealBridge
from research_charts.hlm_live_service_v1 import live_start
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_service_v1 import live_prepare
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def p6_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    for p in (ud, preview, ud / "sim_lab"):
        p.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.delenv("HLM_LIVE_REAL_WRITES", raising=False)
    monkeypatch.delenv("HLM_LIVE_USER_REAL_ARMED", raising=False)
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    from research_charts.hlm_test_isolation_v1 import patch_hlm_registry_and_sim_lab, patch_workspace_user_data_paths

    patch_workspace_user_data_paths(monkeypatch, ud)
    patch_hlm_registry_and_sim_lab(monkeypatch, ud)
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    drow = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.09, created_on_timeframe="5m")
    ws.drawings.add_drawing(drow)
    assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action="hedge_open_50", trigger_direction="down")
    return ws


def test_p6_gate_blocks_writes(p6_env):
  with pytest.raises(Exception):
        assert_p6_exchange_writes_forbidden()


def test_start_returns_execution_plan_without_writes(p6_env):
    prep = live_prepare(p6_env, {"symbol": "DOGEUSDT", "planned_long_qty": "100", "readiness_variant": "B"})
    out = live_start({"symbol": "DOGEUSDT"})
    assert out.get("blocked") is True
    assert out.get("actual_exchange_writes") == 0
    plan = out.get("execution_plan") or {}
    assert plan.get("plan_only") is True
    bridge = HlmLiveRealBridge(
        symbol="DOGEUSDT", live_setup_id=prep["preview"]["live_setup_id"], preview=prep["preview"]
    )
    assert bridge.plan_start().get("actual_exchange_writes") == 0