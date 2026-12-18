"""HLM-P7A dry-run exit order integration."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_exit_order_dry_v1 import reset_dry_book_for_tests
from research_charts.hlm_exit_overlays_v1 import overlay_id
from research_charts.hlm_exit_orders_v1 import exit_orders_enabled, enrich_status_with_exit_orders
from research_charts.hlm_exit_service_v1 import handle_exit_chart_event, sync_exit_levels
from research_charts.hlm_hedge_service_v1 import hlm_status
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE_TICK = {
    "symbol": "DOGEUSDT",
    "status": "ok",
    "price_scale": 5,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "source": "test",
}


@pytest.fixture
def dev_env(monkeypatch, tmp_path):
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    ud.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_EXIT_ORDERS_DRY", "1")
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(tmp_path / "pools"))
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    (tmp_path / "pools").mkdir()
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    reset_dry_book_for_tests()
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE_TICK)
    yield reset_workspace_for_tests()
    reset_dry_book_for_tests()
    clear_instrument_cache_for_tests()


def test_exit_orders_enabled_in_dev(monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_EXIT_ORDERS_DRY", "1")
    assert exit_orders_enabled() is True
    monkeypatch.setenv("HLM_EXIT_ORDERS_DRY", "0")
    assert exit_orders_enabled() is False


def test_initial_dry_sync_long_tp_short_sl(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    st = sync_exit_levels(hlm_status(dev_env, symbol="DOGEUSDT"))
    assert st.get("exit_orders", {}).get("mode") == "DRY_RUN"
    legs = st["exit_orders"]["legs"]
    assert legs["long_tp"]["sync_status"] == "SYNCED"
    assert legs["long_tp"]["position_idx"] == 1
    assert legs["short_sl"]["sync_status"] == "SYNCED"
    assert legs["short_sl"]["position_idx"] == 2
    assert legs["long_tp"]["confirmed_price"] == st["exit_levels"]["long_tp_price"]


def test_drag_long_tp_amends_dry_order_only(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    st0 = hlm_status(dev_env, symbol="DOGEUSDT")
    setup = st0["hedge_setup_id"]
    oid = overlay_id(setup, "long_tp")
    raw = str(Decimal(st0["combined_be"]["price"]) * Decimal("1.01"))
    resp = handle_exit_chart_event(
        dev_env,
        {"type": "drag", "overlay_id": oid, "price": raw, "symbol": "DOGEUSDT"},
    )
    assert resp.get("success") is True
    hlm = resp["hlm"]
    legs = hlm["exit_orders"]["legs"]
    assert legs["long_tp"]["last_action"] in ("AMEND", "CREATE")
    assert legs["long_tp"]["confirmed_price"] == hlm["exit_levels"]["long_tp_price"]
    st1 = enrich_status_with_exit_orders(hlm_status(dev_env, symbol="DOGEUSDT"))
    assert st1["exit_orders"]["legs"]["long_tp"]["confirmed_price"] == hlm["exit_levels"]["long_tp_price"]