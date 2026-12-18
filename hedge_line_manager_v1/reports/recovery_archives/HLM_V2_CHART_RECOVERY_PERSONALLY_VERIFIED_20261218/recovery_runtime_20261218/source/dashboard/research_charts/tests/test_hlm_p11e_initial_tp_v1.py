"""HLM-LIVE-P11E — initial manual long TP before first hedge fill."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_exit_state_v1 import load_exit_state
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_mock_session_v1 import open_mock_session
from research_charts.hlm_live_service_v1 import live_mock_fill, live_mock_start, live_prepare
from research_charts.hlm_exit_service_v1 import sync_exit_levels
from research_charts.hlm_hedge_service_v1 import hlm_status
from research_charts.hlm_exit_phase_v1 import initial_phase_active
from research_charts.hlm_exit_state_v1 import load_exit_state

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def p11e_env(monkeypatch, tmp_path):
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
    ws = ws_mod.reset_workspace_for_tests()
    for act, px, d in [("hedge_open_50", 0.09, "down")]:
        drow = ws._trp["make_hline"](symbol="DOGEUSDT", price=px, created_on_timeframe="5m")
        ws.drawings.add_drawing(drow)
        assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=d)
    tp_row = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.07, created_on_timeframe="5m")
    ws.drawings.add_drawing(tp_row)
    assign_hedge_action(ws, drawing_id=tp_row.drawing_id, hedge_action="initial_long_tp", trigger_direction="up")
    return ws


def _prep(ws, qty="100"):
    return live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": qty,
            "entry_type": "Market",
            "readiness_variant": "B",
        },
    )


def test_a_long_fill_initial_tp_active(p11e_env):
    prep = _prep(p11e_env)
    sid = prep["preview"]["live_setup_id"]
    assert prep["preview"]["strategy"]["initial_long_tp_price"] == "0.07"
    assert prep["preview"]["strategy"]["exit_phase"] == "initial"
    st = live_mock_start({"symbol": "DOGEUSDT"})
    oid = st["placed_orders"][0]["order_id"]
    fr = live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid, "fill_price": "0.06"})
    sess = open_mock_session("DOGEUSDT", sid)
    tp = (sess.book.trading_stops.get("long_tp") or {}).get("price")
    assert tp == "0.07"
    be = Decimal(str(fr["combined_be"]["price"]))
    assert be != Decimal("0.07")
    assert len([o for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_open_50"]) == 1


def test_b_initial_tp_filled_cancels_hedges(p11e_env):
    prep = _prep(p11e_env)
    sid = prep["preview"]["live_setup_id"]
    st = live_mock_start({"symbol": "DOGEUSDT"})
    oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid, "fill_price": "0.06"})
    out = live_mock_fill({"symbol": "DOGEUSDT", "mock_long_tp_fill": True, "fill_price": "0.07"})
    sess = open_mock_session("DOGEUSDT", sid)
    assert out.get("setup_completed") is True
    assert sess.book.long_qty == Decimal("0")
    open_h = [o for o in sess.book.orders.values() if o.get("status") in ("New", "Created") and o.get("hedge_action") != "main_long_open"]
    assert not open_h


def test_c_hedge_fill_switches_to_dynamic_tp(p11e_env):
    prep = _prep(p11e_env)
    sid = prep["preview"]["live_setup_id"]
    st = live_mock_start({"symbol": "DOGEUSDT"})
    oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid, "fill_price": "0.06"})
    sess = open_mock_session("DOGEUSDT", sid)
    assert sess.book.trading_stops["long_tp"]["price"] == "0.07"
    hoid = next(o["order_id"] for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_open_50")
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": hoid, "fill_price": "0.09"})
    sess = open_mock_session("DOGEUSDT", sid)
    assert sess.dynamic_exits_armed is True
    new_tp = sess.book.trading_stops.get("long_tp", {}).get("price")
    assert new_tp != "0.07"
    assert sess.book.trading_stops.get("short_sl", {}).get("status") == "Active"


def test_i_live_prepare_config_only(p11e_env):
    prep = _prep(p11e_env)
    assert prep["preview"]["source_sim_ref"]["sim_fill_count"] == 0
    assert prep["preview"]["strategy"]["initial_long_tp_price"] == "0.07"


def test_d_initial_tp_drag_updates_trading_stop(p11e_env):
    prep = _prep(p11e_env)
    sid = prep["preview"]["live_setup_id"]
    st = live_mock_start({"symbol": "DOGEUSDT"})
    oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid, "fill_price": "0.06"})
    sess = open_mock_session("DOGEUSDT", sid)
    assert sess.book.trading_stops["long_tp"]["price"] == "0.07"
    out = sess.execute_exit_line_cr(leg="long_tp", new_price="0.072")
    assert out.get("ok") is True
    assert sess.book.trading_stops["long_tp"]["price"] == "0.072"
    assert Decimal(sess.manual_exit_overrides.get("long_tp")) == Decimal("0.072")


def test_e_partial_entry_with_initial_tp(p11e_env):
    prep = _prep(p11e_env, qty="100")
    sid = prep["preview"]["live_setup_id"]
    st = live_mock_start({"symbol": "DOGEUSDT"})
    oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid, "fill_price": "0.06", "fill_qty": "50"})
    sess = open_mock_session("DOGEUSDT", sid)
    assert sess.book.long_qty == Decimal("50")
    assert sess.book.trading_stops["long_tp"]["price"] == "0.07"
    hedge = [o for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_open_50"]
    assert len(hedge) == 1
    assert Decimal(str(hedge[0]["qty"])) == Decimal("25")
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid, "fill_price": "0.06", "fill_qty": "50"})
    sess = open_mock_session("DOGEUSDT", sid)
    assert sess.book.long_qty == Decimal("100")
    assert sess.book.trading_stops["long_tp"]["price"] == "0.07"
    assert load_exit_state(sess.base_setup_id, symbol="DOGEUSDT") is not None


def test_f_close_cycle_stays_dynamic_after_hedge_fill(p11e_env):
    for act, px, d in [
        ("hedge_close_25", 0.11, "up"),
        ("hedge_close_rest", 0.12, "up"),
        ("re_hedge_50", 0.085, "down"),
    ]:
        drow = p11e_env._trp["make_hline"](symbol="DOGEUSDT", price=px, created_on_timeframe="5m")
        p11e_env.drawings.add_drawing(drow)
        assign_hedge_action(p11e_env, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=d)
    prep = _prep(p11e_env, qty="100")
    sid = prep["preview"]["live_setup_id"]
    st = live_mock_start({"symbol": "DOGEUSDT"})
    oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid, "fill_price": "0.06"})
    sess = open_mock_session("DOGEUSDT", sid)
    hoid = next(o["order_id"] for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_open_50")
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": hoid, "fill_price": "0.09"})
    sess = open_mock_session("DOGEUSDT", sid)
    assert sess.dynamic_exits_armed is True
    ex = load_exit_state(sess.base_setup_id, symbol="DOGEUSDT")
    assert ex is not None and ex.dynamic_exits_armed is True
    assert not initial_phase_active(ex, dynamic_armed=True)

    def _fill(act, price):
        oid2 = next(o["order_id"] for o in sess.book.orders.values() if o.get("hedge_action") == act and o.get("status") == "New")
        live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid2, "fill_price": price})
        return open_mock_session("DOGEUSDT", sid)

    sess = _fill("hedge_close_25", "0.11")
    sess = _fill("hedge_close_rest", "0.12")
    sess = _fill("re_hedge_50", "0.085")
    assert sess.dynamic_exits_armed is True
    assert sess.book.trading_stops.get("short_sl", {}).get("status") == "Active"
    assert sess.book.trading_stops.get("long_tp", {}).get("status") == "Active"


def test_g_initial_tp_with_prior_hedge_fill_flattens_short(p11e_env):
    prep = _prep(p11e_env)
    sid = prep["preview"]["live_setup_id"]
    st = live_mock_start({"symbol": "DOGEUSDT"})
    oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid, "fill_price": "0.06"})
    hoid = next(
        o["order_id"]
        for o in open_mock_session("DOGEUSDT", sid).book.orders.values()
        if o.get("hedge_action") == "hedge_open_50"
    )
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": hoid, "fill_price": "0.09"})
    out = live_mock_fill({"symbol": "DOGEUSDT", "mock_long_tp_fill": True, "fill_price": "0.07"})
    sess = open_mock_session("DOGEUSDT", sid)
    assert out.get("setup_completed") is True
    assert sess.book.long_qty == Decimal("0")
    assert sess.book.short_qty == Decimal("0")
    open_h = [
        o
        for o in sess.book.orders.values()
        if o.get("status") in ("New", "Created") and o.get("hedge_action") not in (None, "main_long_open")
    ]
    assert not open_h


def test_h_reset_allows_initial_phase_again(p11e_env, monkeypatch):
    from research_charts.hlm_manual_sim_service_v1 import sim_reset

    _prep(p11e_env)
    sim_reset(p11e_env, "DOGEUSDT", confirmed=True)
    st = hlm_status(p11e_env, symbol="DOGEUSDT")
    st = sync_exit_levels(st)
    setup = st["hedge_setup_id"]
    assert load_exit_state(setup, symbol="DOGEUSDT") is None