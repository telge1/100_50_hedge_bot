"""P4 — Productive REAL TRADING vs SIMULATOR tabs, assign lane wiring, chart isolation (contract + backend)."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from research_charts.hlm_drawing_ownership_v1 import HLM_SIM_OWNER
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_live_drawing_ref_v1 import HLM_LIVE_PREVIEW_OWNERSHIP
from research_charts.hlm_live_service_v1 import live_prepare
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry, sim_reset as sim_reset_service
from research_charts.hlm_setup_lane_v1 import live_chart_setup_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.workspace_session import reset_workspace_for_tests

ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_ROOT = ROOT
HLM_JS = DASHBOARD_ROOT / "static/js/research/hlm_hedge_manager_v1.js"
RC_JS = DASHBOARD_ROOT / "static/js/research/research_charts.js"
CHART_JS = DASHBOARD_ROOT / "static/research_trp/chart.js"
HTML = DASHBOARD_ROOT / "templates/research_charts.html"
_SYM = "DOGEUSDT"
_REG = "hlm-p4-ui"
_DOGE = {
    "symbol": _SYM,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture()
def p4_env(monkeypatch, tmp_path):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "p4")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    paths["sim"].joinpath("hlm_symbol_setups.json").write_text(json.dumps({_SYM: _REG}), encoding="utf-8")
    ws = reset_workspace_for_tests()
    return {"ws": ws, "paths": paths}


def _hline(ws, price: float):
    d = ws._trp["make_hline"](symbol=_SYM, price=price, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    return d


def test_p4_ui_tabs_and_sim_panel_contract():
    html = HTML.read_text(encoding="utf-8")
    assert 'id="hlmTabBtnReal"' in html
    assert 'id="hlmTabBtnSim"' in html
    assert 'id="hlmTabPanelReal"' in html
    assert 'id="hlmTabPanelSim"' in html
    assert 'id="hlmSimLabSection"' in html
    sim_panel = html.split('id="hlmTabPanelSim"', 1)[1][:4000]
    assert "hlmSimLabSection" in sim_panel
    assert 'id="hlmRealActiveAwayBanner"' in html
    mgr = HLM_JS.read_text(encoding="utf-8")
    assert "hlm_operator_ui_mode:" in mgr
    assert 'drawing_lane: lane' in mgr or "drawing_lane: lane," in mgr
    assert "getOperatorUiMode() === \"sim\" ? \"sim\" : \"live\"" in mgr
    assert "bindOperatorTabs" in mgr
    assert "applyOperatorUiMode" in mgr
    assert "mirrorTradeEntryFieldsToSimLab" in mgr
    assert "bindTradeEntryControls" in mgr
    trade_bind = mgr.split("function bindTradeEntryControls", 1)[1].split("function init", 1)[0]
    assert "mirrorTradeEntryFieldsToSimLab" not in trade_bind
    sim_prepare = mgr.split("async function runSimLabPrepareLong", 1)[1].split("async function runOperatorLivePrepareLong", 1)[0]
    assert "mirrorTradeEntryFieldsToSimLab" not in sim_prepare
    rc = RC_JS.read_text(encoding="utf-8")
    assert "filterOverlaysForOperatorUiMode" in rc
    assert "hlmChartInteractionAllowedForOperatorMode" in rc
    assert "SIM-Fill nur im SIMULATOR-Tab" in rc
    chart = CHART_JS.read_text(encoding="utf-8")
    assert "hlmOperatorUiModeIsSim" in chart
    assert "hlmOperatorUiModeIsReal" in chart


def test_p4_assign_live_lane_metadata(p4_env):
    ws = p4_env["ws"]
    d = _hline(ws, 0.04910)
    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action="hedge_open_50",
        trigger_direction="down",
        drawing_lane="live",
    )
    ws.persist_drawings()
    meta = ws.drawings.get_drawing(d.drawing_id).metadata or {}
    assert str(meta.get("owner") or "") == HLM_LIVE_PREVIEW_OWNERSHIP
    assert str(meta.get("hedge_setup_id") or "").endswith("-live")


def test_p4_assign_sim_lane_independent_of_real_prepare(p4_env):
    ws = p4_env["ws"]
    live_d = _hline(ws, 0.04930)
    assign_hedge_action(
        ws,
        drawing_id=live_d.drawing_id,
        hedge_action="hedge_open_50",
        trigger_direction="down",
        drawing_lane="live",
    )
    live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "100",
            "entry_type": "Limit",
            "limit_price": "0.04950",
            "force_refresh": True,
        },
    )
    sim_d = _hline(ws, 0.04720)
    assign_hedge_action(
        ws,
        drawing_id=sim_d.drawing_id,
        hedge_action="hedge_open_50",
        trigger_direction="down",
        drawing_lane="sim",
    )
    ws.persist_drawings()
    sim_meta = ws.drawings.get_drawing(sim_d.drawing_id).metadata or {}
    live_meta = ws.drawings.get_drawing(live_d.drawing_id).metadata or {}
    assert sim_meta.get("owner") == HLM_SIM_OWNER
    assert live_meta.get("owner") == HLM_LIVE_PREVIEW_OWNERSHIP
    assert sim_meta.get("hedge_setup_id") == _REG
    assert live_meta.get("hedge_setup_id") == live_chart_setup_id(_REG)


def test_p4_sim_reset_preserves_live_lane_drawings(p4_env):
    ws = p4_env["ws"]
    live_d = _hline(ws, 0.04900)
    assign_hedge_action(
        ws,
        drawing_id=live_d.drawing_id,
        hedge_action="hedge_open_50",
        trigger_direction="down",
        drawing_lane="live",
    )
    sim_d = _hline(ws, 0.04800)
    assign_hedge_action(
        ws,
        drawing_id=sim_d.drawing_id,
        hedge_action="hedge_open_50",
        trigger_direction="down",
        drawing_lane="sim",
    )
    sim_prepare_entry(ws, {"symbol": _SYM, "order_type": "Limit", "qty": "50", "limit_price": "0.04700"})
    before_live = deepcopy(ws.drawings.get_drawing(live_d.drawing_id).metadata)
    sim_reset_service(ws, _SYM, confirmed=True)
    after_live = ws.drawings.get_drawing(live_d.drawing_id).metadata or {}
    assert after_live.get("hedge_action") == before_live.get("hedge_action")
    assert str(after_live.get("hedge_setup_id") or "").endswith("-live")