"""HLM-P6A combined BE exit lines."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_exit_overlays_v1 import overlay_id
from research_charts.hlm_exit_service_v1 import (
    append_hlm_exit_overlays,
    handle_exit_chart_event,
    sync_exit_levels,
)
from research_charts.hlm_exit_state_v1 import HlmExitLevelState, load_exit_state, save_exit_state
from research_charts.hlm_hedge_service_v1 import hlm_status
from research_charts.hlm_instrument_precision_v1 import (
    clear_instrument_cache_for_tests,
    format_trade_price,
    prime_instrument_cache,
)
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE_TICK = {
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


@pytest.fixture(autouse=True)
def _doge_instrument():
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE_TICK)
    yield
    clear_instrument_cache_for_tests()


@pytest.fixture
def dev_env(monkeypatch, tmp_path):
    import research_charts.workspace_session as ws_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod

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


def test_overlays_include_be_tp_sl(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    st = hlm_status(dev_env, symbol="DOGEUSDT")
    ovs = append_hlm_exit_overlays([], "DOGEUSDT", dev_env)
    kinds = {(o.get("metadata") or {}).get("hlm_exit_kind") for o in ovs}
    assert "combined_be" in kinds
    assert "long_tp" in kinds
    assert "short_sl" in kinds
    be = next(o for o in ovs if (o.get("metadata") or {}).get("hlm_exit_kind") == "combined_be")
    assert be["style"]["line_style"] == "dashed"
    assert (be.get("metadata") or {}).get("locked") is True
    assert str(st["combined_be"]["price"]) == str(be["price"])


def test_initial_tp_sl_match_be(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    st = hlm_status(dev_env, symbol="DOGEUSDT")
    ex = st["exit_levels"]
    be = st["combined_be"]["price"]
    assert ex["exit_status"] == "SIMULATION"
    from research_charts.hlm_exit_orders_v1 import bootstrap_be_exit_prices

    ltp, slp = bootstrap_be_exit_prices(st)
    assert ex["long_tp_price"] == format_trade_price("DOGEUSDT", ltp)
    assert ex["short_sl_price"] == format_trade_price("DOGEUSDT", slp)


def test_drag_long_tp_keeps_be(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    st = hlm_status(dev_env, symbol="DOGEUSDT")
    setup = st["hedge_setup_id"]
    be0 = st["combined_be"]["price"]
    new_tp = str(Decimal(be0) * Decimal("1.005"))
    oid = overlay_id(setup, "long_tp")
    resp = handle_exit_chart_event(
        dev_env,
        {"type": "drag", "overlay_id": oid, "price": new_tp, "symbol": "DOGEUSDT"},
    )
    assert resp.get("success") is True
    st2 = resp["hlm"]
    assert st2["combined_be"]["price"] == be0
    assert st2["exit_levels"]["long_tp_price"] == format_trade_price("DOGEUSDT", new_tp)


def test_no_reset_on_same_revision(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    st = hlm_status(dev_env, symbol="DOGEUSDT")
    setup = st["hedge_setup_id"]
    custom = str(Decimal(st["combined_be"]["price"]) * Decimal("1.01"))
    handle_exit_chart_event(
        dev_env,
        {"type": "drag", "overlay_id": overlay_id(setup, "long_tp"), "price": custom, "symbol": "DOGEUSDT"},
    )
    st2 = hlm_status(dev_env, symbol="DOGEUSDT")
    assert st2["exit_levels"]["long_tp_price"] == format_trade_price("DOGEUSDT", custom)


def test_reset_on_revision_change(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    st = hlm_status(dev_env, symbol="DOGEUSDT")
    setup = st["hedge_setup_id"]
    be = st["combined_be"]["price"]
    handle_exit_chart_event(
        dev_env,
        {
            "type": "drag",
            "overlay_id": overlay_id(setup, "long_tp"),
            "price": str(Decimal(be) * Decimal("1.02")),
            "symbol": "DOGEUSDT",
        },
    )
    state = load_exit_state(setup, symbol="DOGEUSDT")
    assert state
    save_exit_state(
        HlmExitLevelState(
            hedge_setup_id=setup,
            symbol="DOGEUSDT",
            long_tp_price=state.long_tp_price,
            short_sl_price=state.short_sl_price,
            applied_revision="stale-rev-test",
            selected_exit=state.selected_exit,
        )
    )
    st2 = hlm_status(dev_env, symbol="DOGEUSDT")
    from research_charts.hlm_exit_orders_v1 import bootstrap_be_exit_prices

    ltp, slp = bootstrap_be_exit_prices(st2)
    assert st2["exit_levels"]["long_tp_price"] == format_trade_price("DOGEUSDT", ltp)
    assert st2["exit_levels"]["short_sl_price"] == format_trade_price("DOGEUSDT", slp)


def test_xrp_no_short_sl_line(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    ovs = append_hlm_exit_overlays([], "XRPUSDT", dev_env)
    kinds = [(o.get("metadata") or {}).get("hlm_exit_kind") for o in ovs]
    assert "short_sl" not in kinds


def test_btc_missing_no_overlays(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    ovs = append_hlm_exit_overlays([], "BTCUSDT", dev_env)
    assert ovs == []


def test_distance_pct_formula():
    from research_charts.hlm_exit_state_v1 import distance_pct

    be = Decimal("0.06220053")
    tp = be * Decimal("1.005")
    d = distance_pct(tp, be)
    assert abs(d - Decimal("0.5")) < Decimal("0.01")