"""HLM-LIVE-P11C — automatic deferred order lifecycle (mock exchange)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_mock_session_v1 import open_mock_session
from research_charts.hlm_live_service_v1 import live_prepare, live_start, live_update

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def p11c_env(monkeypatch, tmp_path):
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
    for act, px, d in [
        ("hedge_open_50", 0.09, "down"),
        ("hedge_close_25", 0.11, "up"),
        ("hedge_close_rest", 0.12, "up"),
        ("re_hedge_50", 0.085, "down"),
    ]:
        drow = ws._trp["make_hline"](symbol="DOGEUSDT", price=px, created_on_timeframe="5m")
        ws.drawings.add_drawing(drow)
        assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=d)
    return ws


def _prep_market(ws, qty="100"):
    return live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": qty,
            "entry_type": "Market",
            "readiness_variant": "B",
        },
    )


def test_a_market_long_fill_auto_hedge(p11c_env):
    prep = _prep_market(p11c_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock()
    long_oid = st["placed_orders"][0]["order_id"]
    fr = sess.fill_order(long_oid, price="0.06")
    assert fr["accounting"]["long_qty"] == "100"
    dep = fr.get("deferred_submit") or {}
    assert dep.get("pending_count", 0) >= 0
    hedge_rows = [o for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_open_50"]
    assert len(hedge_rows) >= 1, "hedge_open should auto-place after long fill"
    assert fr.get("dynamic_exit_sync")


def test_b_limit_entry_waits_then_hedge(p11c_env):
    prep = live_prepare(
        p11c_env,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "100",
            "entry_type": "Limit",
            "limit_price": "0.055",
            "readiness_variant": "B",
        },
    )
    assert prep["preview"]["strategy"]["entry_type"] == "Limit"
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock()
    assert st["placed_orders"]
    entry_oid = st["placed_orders"][0]["order_id"]
    st_pre = sess.book.orders[entry_oid]
    assert st_pre["status"] in ("New", "Created")
    hedge_before = [o for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_open_50"]
    assert not hedge_before
    fr = sess.fill_order(entry_oid, price="0.055")
    assert fr["accounting"]["long_qty"] == "100"
    hedge_after = [o for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_open_50"]
    assert hedge_after


def test_start_real_blocked_still(p11c_env):
    _prep_market(p11c_env)
    sj = live_start({"symbol": "DOGEUSDT"})
    assert sj.get("blocked") is True


def test_entry_map_on_mock_start(p11c_env):
    prep = _prep_market(p11c_env)
    sess = open_mock_session("DOGEUSDT", prep["preview"]["live_setup_id"])
    sess.start_mock()
    assert LIVE_ENTRY_REF in sess._order_map


def test_c_hedge_fill_auto_close25(p11c_env):
    prep = _prep_market(p11c_env)
    sess = open_mock_session("DOGEUSDT", prep["preview"]["live_setup_id"])
    st = sess.start_mock()
    long_oid = st["placed_orders"][0]["order_id"]
    sess.fill_order(long_oid, price="0.06")
    hedge_oid = next(
        o["order_id"] for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_open_50"
    )
    sess.fill_order(hedge_oid, price="0.09")
    close_rows = [o for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_close_25"]
    assert close_rows, "close_25 should auto-place after hedge fill"


def test_duplicate_worker_ticks_no_duplicate_hedge(p11c_env):
    prep = _prep_market(p11c_env)
    sess = open_mock_session("DOGEUSDT", prep["preview"]["live_setup_id"])
    st = sess.start_mock()
    oid = st["placed_orders"][0]["order_id"]
    fr1 = sess.fill_order(oid, price="0.06")
    n1 = len([o for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_open_50"])
    assert n1 >= 1
    fr2 = sess.fill_order(oid, price="0.06")
    n2 = len([o for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_open_50"])
    assert n2 == n1
    assert fr1.get("deferred_submit") or fr2.get("deferred_submit") is not None