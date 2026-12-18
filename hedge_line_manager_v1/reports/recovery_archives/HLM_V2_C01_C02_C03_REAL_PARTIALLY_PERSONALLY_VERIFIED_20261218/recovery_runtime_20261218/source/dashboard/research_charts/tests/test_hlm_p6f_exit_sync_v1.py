"""HLM-P6F: exit drag ↔ panel sync + instrument tick rounding."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_expected_exit_pnl_v1 import expected_net_pnl_at_exits
from research_charts.hlm_exit_overlays_v1 import overlay_id
from research_charts.hlm_exit_service_v1 import handle_exit_chart_event, sync_exit_levels
from research_charts.hlm_exit_state_v1 import load_exit_state
from research_charts.hlm_hedge_service_v1 import hlm_status
from research_charts.hlm_instrument_precision_v1 import (
    clear_instrument_cache_for_tests,
    prime_instrument_cache,
    round_trade_price,
)
from research_charts.workspace_session import reset_workspace_for_tests


DOGE_TICK = {
    "symbol": "DOGEUSDT",
    "status": "ok",
    "price_scale": 5,
    "tick_size": "0.00001",
    "min_price": "0.00001",
    "max_price": "1999.99998",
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
    monkeypatch.setenv("HLM_EXIT_ORDERS_DRY", "0")
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(tmp_path / "pools"))
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    (tmp_path / "pools").mkdir()
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    return reset_workspace_for_tests()


@pytest.fixture(autouse=True)
def _doge_instrument():
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", DOGE_TICK)
    yield
    clear_instrument_cache_for_tests()


def test_round_trade_price_doge():
    assert round_trade_price("DOGEUSDT", "0.0649134") == Decimal("0.06491")


def test_drag_long_tp_matches_panel_and_overlay(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    st = hlm_status(dev_env, symbol="DOGEUSDT")
    setup = st["hedge_setup_id"]
    raw_tp = "0.0649134"
    oid = overlay_id(setup, "long_tp")
    resp = handle_exit_chart_event(
        dev_env,
        {"type": "drag", "overlay_id": oid, "price": raw_tp, "symbol": "DOGEUSDT"},
    )
    assert resp.get("success") is True
    want = "0.06491"
    assert resp["hlm"]["exit_levels"]["long_tp_price"] == want
    st2 = hlm_status(dev_env, symbol="DOGEUSDT")
    assert st2["exit_levels"]["long_tp_price"] == want
    state = load_exit_state(setup, symbol="DOGEUSDT")
    assert state and format(state.long_tp_price, "f") == want


def test_reference_expected_exit_pnl_at_chart_prices():
    q_l = Decimal("10000")
    q_s = Decimal("5000")
    p_l = Decimal("0.060000")
    p_s = Decimal("0.058000")
    long_exit = Decimal("0.064913")
    short_exit = Decimal("0.064199")
    long_pnl, short_pnl, f_exit, net = expected_net_pnl_at_exits(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        long_exit=long_exit,
        short_exit=short_exit,
        r_gross=Decimal("0"),
        f_paid=Decimal("0"),
        funding_net=Decimal("0"),
    )
    assert long_pnl.quantize(Decimal("0.01")) == Decimal("49.13")
    assert short_pnl == Decimal("-30.99500000")
    assert f_exit.quantize(Decimal("0.0001")) == Decimal("0.5336")
    assert net.quantize(Decimal("0.01")) == Decimal("17.60")
    base = q_l * p_l
    pct = (net / base * Decimal("100")).quantize(Decimal("0.01"))
    assert pct == Decimal("2.93")