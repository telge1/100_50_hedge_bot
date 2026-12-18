"""P2 acceptance gate — extended safety coverage."""

from __future__ import annotations

import hashlib

import pytest

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_gate_v1 import HlmLiveExecutionForbidden, assert_live_execution_locked
from research_charts.hlm_live_service_v1 import live_drag, live_prepare, live_start
from research_charts.hlm_manual_sim_lab_v1 import ensure_bundle
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def live_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True)
    preview.mkdir(parents=True)
    (ud / "sim_lab").mkdir()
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
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.1, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50")
    return {"ws": ws, "ud": ud, "preview": preview}


def test_transfer_excludes_sim_fills_and_be(live_env):
    ws = live_env["ws"]
    bundle = ensure_bundle(symbol="DOGEUSDT", hedge_setup_id="hlm-dogeusdt-test")
    out = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "100"})
    prev = out["preview"]
    assert prev["source_sim_ref"]["sim_fill_count"] == len(bundle.fills)
    assert "sim fills not copied" in prev["source_sim_ref"]["note"]
    assert "combined_be" not in str(prev.get("strategy"))
    assert not prev.get("live_armed")


def test_stale_revision_blocked(live_env):
    ws = live_env["ws"]
    prep = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "100"})
    line = prep["preview"]["action_lines"][0]
    with pytest.raises(HlmHedgeValidationError, match="stale preview revision"):
        live_drag(
            ws,
            {
                "symbol": "DOGEUSDT",
                "sim_drawing_id": line["sim_drawing_id"],
                "trigger_price": "0.11",
                "revision": 0,
            },
        )


def test_start_locked_even_with_valid_preview(live_env, monkeypatch):
    ws = live_env["ws"]
    live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "100"})
    monkeypatch.setenv("HLM_LIVE_ARMED", "0")
    sj = live_start({"symbol": "DOGEUSDT"})
    assert sj.get("blocked") is True


def test_armed_env_forbidden(monkeypatch):
    monkeypatch.setenv("HLM_LIVE_ARMED", "1")
    with pytest.raises(HlmLiveExecutionForbidden):
        assert_live_execution_locked()


def test_sim_ledger_bytes_unchanged(live_env):
    ws = live_env["ws"]
    ud = live_env["ud"]
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (ud / "sim_lab").glob("*.json")}
    live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "50"})
    live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "50", "force_refresh": True})
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (ud / "sim_lab").glob("*.json")}
    assert before == after