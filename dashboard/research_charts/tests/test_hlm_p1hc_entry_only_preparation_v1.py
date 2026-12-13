"""P1H-C — Independent REAL entry preparation (no hedge lines required).

Readiness mock tests stub ``private_read_status`` explicitly; ``HLM_LIVE_READINESS_MOCK``
alone does not imply private authentication (see Phase 1g.1 fixture module).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_preview_sync_v1 import SYNC_SYNCED  # noqa: E402
from research_charts.hlm_live_service_v1 import live_prepare, live_start, live_validate, validate_preview_doc  # noqa: E402
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry  # noqa: E402
from research_charts.tests.hlm_p1hc_readiness_fixture_v1 import (  # noqa: E402
    DOGE_INSTRUMENT_META,
    explicit_private_read_failure,
    explicit_private_read_success,
    patch_p1hc_stable_preflight_boundary,
)
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = dict(DOGE_INSTRUMENT_META)


@pytest.fixture
def p1hc_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    patch_p1hc_stable_preflight_boundary(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.private_read_status",
        explicit_private_read_success,
    )
    return {"ws": reset_workspace_for_tests()}


@pytest.mark.parametrize("qty", ["200", "400"])
def test_entry_only_without_hedge_lines_ready(p1hc_env, qty):
    ws = p1hc_env["ws"]
    sim_prepare_entry(ws, {"symbol": "DOGEUSDT", "qty": qty, "order_type": "Limit", "limit_price": "0.05537"})
    prep = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": qty,
            "entry_type": "Limit",
            "limit_price": "0.05537",
        },
    )
    prev = prep["preview"]
    assert prev["strategy"]["planned_long_qty"] == qty
    assert prev["strategy"]["preparation_mode"] == "entry_only"
    assert prev["action_lines"] == []
    val = validate_preview_doc(prev)
    assert val["entry_valid"] is True
    assert val["entry_only"] is True
    assert val["valid"] is False
    assert prev["sync_state"]["status"] == SYNC_SYNCED

    check = live_validate({"symbol": "DOGEUSDT"}, session=ws)
    v = validate_preview_doc(check["preview"])
    assert v["ready_for_start"] is True
    assert "PREVIEW_SIM_SYNC_STALE" not in (v.get("exchange_blockers") or [])


def test_entry_only_start_requires_hedge_confirm(p1hc_env):
    ws = p1hc_env["ws"]
    live_prepare(
        ws,
        {"symbol": "DOGEUSDT", "planned_long_qty": "200", "entry_type": "Limit", "limit_price": "0.05537"},
    )
    live_validate({"symbol": "DOGEUSDT"}, session=ws)
    blocked = live_start({"symbol": "DOGEUSDT", "user_confirmed_real_start": True})
    assert blocked.get("reason") in ("entry_only_hedge_confirm_required", "preview_not_ready_for_start")
    assert blocked.get("actual_exchange_writes", 0) == 0


def _live_hedge_hline(ws, *, hedge_action: str, price: float, trigger_direction: str = "down"):
    """REAL prepare collects LIVE-lane hedge hlines only (see ``live_chart_setup_id`` filter)."""
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action=hedge_action,
        trigger_direction=trigger_direction,
        drawing_lane="live",
    )
    ws.persist_drawings()
    return d


def test_full_hedge_sim_lane_lines_classified_entry_only(p1hc_env):
    """Chart hlines without LIVE lane metadata are invisible to ``prepare_live_preview``."""
    ws = p1hc_env["ws"]
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.0527, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50")
    ws.persist_drawings()
    prep = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400"})
    assert prep["preview"]["strategy"]["preparation_mode"] == "entry_only"
    assert prep["preview"]["action_lines"] == []


def test_full_hedge_with_lines_still_requires_hedge(p1hc_env):
    ws = p1hc_env["ws"]
    _live_hedge_hline(ws, hedge_action="hedge_open_50", price=0.0527)
    live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400"})
    v = validate_preview_doc(live_validate({"symbol": "DOGEUSDT"}, session=ws)["preview"])
    assert v["preparation_mode"] == "full_hedge"
    assert v["hedge_valid"] is True
    assert v["entry_only"] is False


def test_full_hedge_private_auth_missing_does_not_change_mode(p1hc_env_readiness_mock_only):
    """Preparation mode is structural; private-read gate affects readiness only."""
    ws = p1hc_env_readiness_mock_only["ws"]
    _live_hedge_hline(ws, hedge_action="hedge_open_50", price=0.0527)
    live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400", "entry_type": "Limit", "limit_price": "0.05537"})
    v = validate_preview_doc(live_validate({"symbol": "DOGEUSDT"}, session=ws)["preview"])
    assert v["preparation_mode"] == "full_hedge"
    assert v["ready_for_start"] is False
    assert "PRIVATE_READ_BLOCKED" in (v.get("exchange_blockers") or [])


@pytest.fixture
def p1hc_env_readiness_mock_only(monkeypatch, tmp_path):
    """REAL-armed test env with HLM_LIVE_READINESS_MOCK only (no private-read stub)."""
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("HLM_PRIVATE_READ_ENABLED", raising=False)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    patch_p1hc_stable_preflight_boundary(monkeypatch)
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    return {"ws": reset_workspace_for_tests()}


@pytest.fixture
def p1hc_env_explicit_private_failure(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    patch_p1hc_stable_preflight_boundary(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.private_read_status",
        lambda: explicit_private_read_failure(),
    )
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    return {"ws": reset_workspace_for_tests()}


def _entry_only_validate_ready(ws, qty: str = "200"):
    sim_prepare_entry(ws, {"symbol": "DOGEUSDT", "qty": qty, "order_type": "Limit", "limit_price": "0.05537"})
    live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": qty,
            "entry_type": "Limit",
            "limit_price": "0.05537",
        },
    )
    check = live_validate({"symbol": "DOGEUSDT"}, session=ws)
    return validate_preview_doc(check["preview"]), check


def test_readiness_mock_flag_does_not_bypass_private_auth(p1hc_env_readiness_mock_only):
    ws = p1hc_env_readiness_mock_only["ws"]
    v, check = _entry_only_validate_ready(ws)
    assert v["ready_for_start"] is False
    assert "PRIVATE_READ_BLOCKED" in (v.get("exchange_blockers") or [])
    pf = check["preview"].get("exchange_preflight") or {}
    assert pf.get("private_authenticated") is False


def test_explicit_private_read_failure_blocks_start(p1hc_env_explicit_private_failure):
    ws = p1hc_env_explicit_private_failure["ws"]
    v, check = _entry_only_validate_ready(ws)
    assert v["ready_for_start"] is False
    assert "PRIVATE_READ_BLOCKED" in (v.get("exchange_blockers") or [])
    pf = check["preview"].get("exchange_preflight") or {}
    assert pf.get("private_authenticated") is False
    start = live_start({"symbol": "DOGEUSDT", "user_confirmed_real_start": True})
    assert start.get("actual_exchange_writes", 0) == 0
    assert start.get("reason") in ("preview_not_ready_for_start", "private_read_blocked", "entry_only_hedge_confirm_required")


def test_frontend_start_gate_entry_only(p1hc_env):
    js_path = DASHBOARD_ROOT / "static" / "js" / "research" / "hlm_hedge_manager_v1.js"
    text = js_path.read_text(encoding="utf-8")
    assert "user_confirmed_entry_only_no_hedge" in text
    assert "hlmLiveEntryValid" in text
    assert "__HLM_LIVE_START_BUTTON_ENABLED_FN" in text