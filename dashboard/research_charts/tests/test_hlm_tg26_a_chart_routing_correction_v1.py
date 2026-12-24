"""TG26-A — chart routing for initial LONG TP bind + BE exit drag roles."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_real_chart_sync_v1 import real_chart_assign  # noqa: E402
from research_charts.hlm_live_service_v1 import live_prepare  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

RC = DASHBOARD_ROOT / "static/js/research/research_charts.js"
HLM = DASHBOARD_ROOT / "static/js/research/hlm_hedge_manager_v1.js"
CHART = DASHBOARD_ROOT / "static/research_trp/chart.js"

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


def test_be_exit_trading_drag_roles_registered_independent():
    hlm = HLM.read_text(encoding="utf-8")
    chart = CHART.read_text(encoding="utf-8")
    rc = RC.read_text(encoding="utf-8")
    assert 'if (hk === "long_tp") return "long_tp"' in chart
    assert 'if (hk === "short_sl") return "short_sl"' in chart
    assert 'if (hk === "short_tp") return "short_tp"' in chart
    assert 'if (hk === "long_sl") return "long_sl"' in chart
    assert 'if (r === "long_tp") return ["long_tp"' in hlm
    assert 'if (r === "short_sl") return ["short_sl"]' in hlm
    assert "function hlmHandleRealExitLegDrag" in rc
    branch = rc[rc.index("const wsBodyExitBranch") : rc.index("if (isHlmExitDrag && hlmExitDragTraceKey && !wsBodyExitBranch)")]
    assert "wsBody.real_exit_drag" in branch
    assert "hlmHandleRealExitLegDrag" in rc
    assert 'exitKind = "short_tp"' in rc
    assert 'exitKind = "long_sl"' in rc


def test_be_overlay_drag_handler_metadata():
    from research_charts.hlm_exit_overlays_v1 import build_exit_overlay_payloads

    rows = build_exit_overlay_payloads(
        hedge_setup_id="hlm-dogeusdt-test",
        symbol="DOGEUSDT",
        combined_be_price="0.05",
        long_tp_price="0.051",
        short_sl_price="0.049",
        short_open=True,
        selected=None,
    )
    by_kind = {str((r.get("metadata") or {}).get("hlm_exit_kind")): r for r in rows}
    assert by_kind["long_tp"]["metadata"]["drag_handler"] == "long_tp"
    assert by_kind["short_sl"]["metadata"]["drag_handler"] == "short_sl"


@pytest.fixture
def tg26_assign_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("HLM_LIVE_MOCK_EXECUTION", raising=False)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    d_tp = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.04452"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d_tp)
    ws.persist_drawings()
    assign_hedge_action(
        ws,
        drawing_id=d_tp.drawing_id,
        hedge_action="initial_long_tp",
        trigger_direction="up",
        drawing_lane="live",
    )
    d_ho = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.04532"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d_ho)
    assign_hedge_action(
        ws,
        drawing_id=d_ho.drawing_id,
        hedge_action="hedge_open_50",
        trigger_direction="down",
        drawing_lane="live",
    )
    ws.persist_drawings()
    return {"ws": ws, "tp_id": d_tp.drawing_id, "preview_root": preview}


def test_initial_long_tp_chart_assign_sets_chart_line_unified(tg26_assign_env):
    ws = tg26_assign_env["ws"]
    prep = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400", "force_refresh": False})
    sid = prep["preview"]["live_setup_id"]
    out = real_chart_assign(
        ws,
        {
            "symbol": "DOGEUSDT",
            "drawing_id": tg26_assign_env["tp_id"],
            "hedge_action": "initial_long_tp",
            "trigger_direction": "up",
        },
        preview_root=tg26_assign_env["preview_root"],
    )
    assert out.get("ok") is True
    clu = out.get("chart_line_unified") or {}
    assert clu.get("hedge_action") == "initial_long_tp"
    assert str(clu.get("drawing_id") or "") == tg26_assign_env["tp_id"]
    assert clu.get("trigger_price_exchange") == "0.04452"
    stored = load_preview("DOGEUSDT", sid, root=tg26_assign_env["preview_root"])
    assert (stored.get("chart_line_unified") or {}).get("drawing_id") == tg26_assign_env["tp_id"]
    assert stored["strategy"]["initial_long_tp_price"] == "0.04452"