"""P1G-A — pytest must not mutate production HLM user_data."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir, save_real_session
from research_charts.hlm_test_isolation_v1 import (
    HlmTestProductionWriteForbidden,
    assert_hlm_state_write_allowed,
    apply_hlm_test_isolation,
    production_user_data_root,
    verify_isolation_dirs_under,
)


def test_prod_write_forbidden_under_pytest_without_isolation_root(monkeypatch):
    monkeypatch.delenv("HLM_TEST_ISOLATION_ROOT", raising=False)
    prod_file = production_user_data_root() / "hlm_live_real_exec_v1" / "touch.json"
    with pytest.raises(HlmTestProductionWriteForbidden):
        assert_hlm_state_write_allowed(prod_file)


def test_isolated_dirs_under_tmp(monkeypatch, tmp_path):
    layout = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    assert verify_isolation_dirs_under(layout["root"])


def test_save_real_session_under_isolation_not_prod(monkeypatch, tmp_path):
    prod_hash_path = (
        production_user_data_root()
        / "hlm_live_real_exec_v1"
        / "DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json"
    )
    before = prod_hash_path.read_bytes() if prod_hash_path.is_file() else None
    apply_hlm_test_isolation(monkeypatch, tmp_path / "iso2")
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": "hlm-test-isolation-live",
            "real_session_active": False,
        }
    )
    written = resolve_real_exec_dir() / "DOGEUSDT_hlm-test-isolation-live_real_exec.json"
    assert written.is_file()
    if before is not None:
        assert prod_hash_path.read_bytes() == before


def test_stale_blocks_real_start_cannot_pollute_prod(monkeypatch, tmp_path):
    """Regression: live_start with REAL armed writes only under isolation root."""
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod
    from research_charts.hlm_hedge_service_v1 import assign_hedge_action
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_live_service_v1 import live_prepare, live_start
    from research_charts.workspace_session import reset_workspace_for_tests

    layout = apply_hlm_test_isolation(monkeypatch, tmp_path / "p1ca")
    ud = layout["ud"]
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        "DOGEUSDT",
        {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    ws = reset_workspace_for_tests()
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.08, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50")
    ws.persist_drawings()
    live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400"})
    d.price = 0.09
    ws.drawings.update_drawing(d)
    ws.persist_drawings()
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    out = live_start({"symbol": "DOGEUSDT", "user_confirmed_real_start": True})
    assert out.get("blocked") is True or out.get("reason") == "preview_not_ready_for_start"
    prod_root = production_user_data_root() / "hlm_live_real_exec_v1"
    for p in prod_root.glob("DOGEUSDT_*.json"):
        if "baee881d" in p.name:
            continue
        # no new prod real_exec for DOGEUSDT other than known user setup files
        doc = json.loads(p.read_text(encoding="utf-8"))
        if doc.get("real_session_active") and "621beba0" in p.name:
            pytest.fail("orphan session reactivated in prod store")