"""HLM-LIVE-P11F — Reset Simulation regression (P11E initial TP + mock sessions)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_exit_service_v1 import append_hlm_exit_overlays, sync_exit_levels
from research_charts.hlm_exit_state_v1 import load_exit_state
from research_charts.hlm_hedge_service_v1 import (
    assign_hedge_action,
    clear_hedge_action,
    hlm_status,
    list_hedge_lines,
    purge_sim_hedge_hlines_for_reset,
    should_purge_sim_hedge_hline,
)
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_execution_store_v1 import load_session, purge_mock_sessions_for_symbol
from research_charts.hlm_live_mock_session_v1 import mock_session_active, open_mock_session
from research_charts.hlm_live_service_v1 import live_mock_fill, live_mock_start, live_prepare
from research_charts.hlm_manual_sim_lab_v1 import ensure_bundle, ingest_manual_sim_fill
from research_charts.hlm_manual_sim_service_v1 import sim_reset
from research_charts.hlm_setup_registry_v1 import setup_id_for_symbol

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def p11f_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    mock_exec = tmp_path / "mock_exec"
    for p in (ud, preview, mock_exec, ud / "sim_lab", ud / "hlm_worker"):
        p.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_SIM_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_MOCK_EXEC_DATA_DIR", str(mock_exec))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    return ws_mod.reset_workspace_for_tests()


def _assign_initial_tp(ws):
    tp = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.07, created_on_timeframe="5m")
    ws.drawings.add_drawing(tp)
    assign_hedge_action(ws, drawing_id=tp.drawing_id, hedge_action="initial_long_tp", trigger_direction="up")
    ho = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.09, created_on_timeframe="5m")
    ws.drawings.add_drawing(ho)
    assign_hedge_action(ws, drawing_id=ho.drawing_id, hedge_action="hedge_open_50", trigger_direction="down")
    return tp


def test_reset_purges_initial_tp_with_live_preview_ownership_tag(p11f_env):
    ws = p11f_env
    tp = _assign_initial_tp(ws)
    stored = ws.drawings.get_drawing(tp.drawing_id)
    meta = dict(stored.metadata or {})
    meta["ownership"] = "HLM_LIVE_PREVIEW"
    ws.drawings.update_drawing(ws._trp["dc_replace"](stored, metadata=meta))
    setup = setup_id_for_symbol("DOGEUSDT")
    meta2 = dict(ws.drawings.get_drawing(tp.drawing_id).metadata or {})
    assert should_purge_sim_hedge_hline(meta2, hedge_setup_id=setup, symbol="DOGEUSDT")
    out = sim_reset(ws, "DOGEUSDT", confirmed=True)
    assert out["ok"] is True
    assert out["removed_sim_hedge_lines"] >= 2
    assert list_hedge_lines(ws, symbol="DOGEUSDT") == []
    assert load_exit_state(setup, symbol="DOGEUSDT") is None


def test_reset_clears_mock_session_after_initial_tp_fill(p11f_env):
    ws = p11f_env
    _assign_initial_tp(ws)
    prep = live_prepare(
        ws,
        {"symbol": "DOGEUSDT", "planned_long_qty": "100", "entry_type": "Market", "readiness_variant": "B"},
    )
    sid = prep["preview"]["live_setup_id"]
    st = live_mock_start({"symbol": "DOGEUSDT"})
    oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid, "fill_price": "0.06"})
    assert mock_session_active("DOGEUSDT", sid)
    assert open_mock_session("DOGEUSDT", sid).book.long_qty > 0
    out = sim_reset(ws, "DOGEUSDT", confirmed=True)
    assert out.get("removed_mock_sessions", 0) >= 1
    assert not mock_session_active("DOGEUSDT", sid)
    assert load_session("DOGEUSDT", sid) is None


def test_reset_after_hedge_fill_clears_dynamic_exit_state(p11f_env):
    ws = p11f_env
    _assign_initial_tp(ws)
    setup = setup_id_for_symbol("DOGEUSDT")
    b = ensure_bundle(symbol="DOGEUSDT", hedge_setup_id=setup)
    ingest_manual_sim_fill(
        bundle=b,
        hedge_action="main_long_open",
        fill_price=Decimal("0.06"),
        qty=Decimal("100"),
        partial=False,
        drawing_id=None,
        line_price=Decimal("0.06"),
    )
    ingest_manual_sim_fill(
        bundle=b,
        hedge_action="hedge_open_50",
        fill_price=Decimal("0.09"),
        qty=None,
        partial=False,
        drawing_id=None,
        line_price=Decimal("0.09"),
    )
    from research_charts.hlm_exit_phase_v1 import arm_dynamic_exits
    from research_charts.hlm_exit_state_v1 import load_exit_state, save_exit_state

    ex = load_exit_state(setup, symbol="DOGEUSDT")
    if ex:
        save_exit_state(arm_dynamic_exits(ex))
    st = sync_exit_levels(hlm_status(ws, symbol="DOGEUSDT"))
    assert st["exit_levels"].get("exit_phase") == "dynamic"
    out = sim_reset(ws, "DOGEUSDT", confirmed=True)
    assert out["ok"]
    assert load_exit_state(setup, symbol="DOGEUSDT") is None
    st2 = hlm_status(ws, symbol="DOGEUSDT")
    assert Decimal(st2["position"]["long_size"] or 0) == 0
    kinds = {(o.get("metadata") or {}).get("hlm_exit_kind") for o in append_hlm_exit_overlays([], "DOGEUSDT", ws)}
    assert not kinds & {"long_tp", "short_sl", "combined_be"}


def test_reset_idempotent_and_plain_hline_kept(p11f_env):
    ws = p11f_env
    plain = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.05, created_on_timeframe="5m")
    ws.drawings.add_drawing(plain)
    plain_id = plain.drawing_id
    _assign_initial_tp(ws)
    sim_reset(ws, "DOGEUSDT", confirmed=True)
    for _ in range(5):
        again = sim_reset(ws, "DOGEUSDT", confirmed=True)
        assert again["removed_sim_hedge_lines"] == 0
        assert again.get("chart_reload_recommended") is True
    ids = {d.drawing_id for d in ws.drawings.get_drawings("DOGEUSDT", include_hidden=True)}
    assert plain_id in ids


def test_clear_initial_tp_line_then_sim_reset(p11f_env):
    ws = p11f_env
    tp = _assign_initial_tp(ws)
    setup = setup_id_for_symbol("DOGEUSDT")
    assert load_exit_state(setup, symbol="DOGEUSDT") is not None
    clear_hedge_action(ws, drawing_id=tp.drawing_id)
    out = sim_reset(ws, "DOGEUSDT", confirmed=True)
    assert out["ok"]
    assert load_exit_state(setup, symbol="DOGEUSDT") is None


def test_purge_mock_helper_symbol_scoped(tmp_path, monkeypatch):
    root = tmp_path / "mock"
    root.mkdir()
    a = root / "DOGEUSDT_hlm-dogeusdt-abc-live_mock_exec.json"
    b = root / "BTCUSDT_hlm-btc-live_mock_exec.json"
    a.write_text("{}", encoding="utf-8")
    b.write_text("{}", encoding="utf-8")
    n = purge_mock_sessions_for_symbol("DOGEUSDT", root=root)
    assert n == 1
    assert a.is_file() is False
    assert b.is_file() is True