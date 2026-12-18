"""HLM LIVE-P5C — V1 technical acceptance matrix (22 mock scenarios)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_mock_emergency_v1 import assert_foreign_order_blocked, cancel_all_setup_orders
from research_charts.hlm_live_mock_session_v1 import LiveMockSession, open_mock_session
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_service_v1 import live_start
from research_charts.hlm_live_qty_state_v1 import resolve_action_qty
from research_charts.hlm_live_exchange_snapshot_v1 import fixture_snapshot
from research_charts.hlm_live_service_v1 import live_mock_state
from research_charts.hlm_order_ownership_v1 import order_belongs_to_setup, setup_order_link_id
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership
from research_charts.workspace_session import reset_workspace_for_tests
from research_charts.hlm_live_service_v1 import live_prepare

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def p5c_env(monkeypatch, tmp_path):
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
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_MOCK_EXEC_DATA_DIR", str(mock_exec))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    for act, px, d in (
        ("hedge_open_50", 0.09, "down"),
        ("hedge_close_25", 0.08, "down"),
        ("hedge_close_rest", 0.11, "up"),
        ("re_hedge_50", 0.085, "down"),
    ):
        drow = ws._trp["make_hline"](symbol="DOGEUSDT", price=px, created_on_timeframe="5m")
        ws.drawings.add_drawing(drow)
        assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=d)
    return ws


def _sess(ws):
    prep = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "100", "readiness_variant": "B"})
    return open_mock_session("DOGEUSDT", prep["preview"]["live_setup_id"]), prep


def _body(sess):
    return {
        "readiness_variant": "B",
        "mock_long_qty": sess.book.long_qty,
        "mock_short_qty": sess.book.short_qty,
        "mock_close_25_confirmed": sess.book.hedge_close_25_fill_confirmed,
    }


def test_scenario_01_start_long_initial_hedge(p5c_env):
    """#1 START → Long Fill → Initial Hedge."""
    sess, prep = _sess(p5c_env)
    st = sess.start_mock()
    assert st["ok"] and st["placed_orders"]
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    hop = next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50")
    oid = sess.book.place_prepared(hop, hedge_action="hedge_open_50")["order_id"]
    sess.fill_order(oid, price="0.09")
    assert sess.book.short_qty == Decimal("50")


def test_scenario_02_close_25_to_short_25(p5c_env):
    """#2 Short 50 → Close 25 down → Short 25."""
    sess, prep = _sess(p5c_env)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    hoid = sess.book.place_prepared(
        next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50"),
        hedge_action="hedge_open_50",
    )["order_id"]
    sess.fill_order(hoid, price="0.09")
    rebuild_order_preparation(sess.preview, body=_body(sess))
    c25 = next(p for p in sess.preview["prepared_orders"] if p["action"] == "hedge_close_25")
    oid = sess.book.place_prepared(c25, hedge_action="hedge_close_25")["order_id"]
    sess.fill_order(oid, price="0.08")
    assert sess.book.short_qty == Decimal("25")


def test_scenario_03_close_rest_to_zero(p5c_env):
    """#3 Short 25 → Close Rest up → Short 0."""
    sess, prep = _sess(p5c_env)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    hoid = sess.book.place_prepared(
        next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50"),
        hedge_action="hedge_open_50",
    )["order_id"]
    sess.fill_order(hoid, price="0.09")
    rebuild_order_preparation(sess.preview, body=_body(sess))
    c25 = next(p for p in sess.preview["prepared_orders"] if p["action"] == "hedge_close_25")
    oid = sess.book.place_prepared(c25, hedge_action="hedge_close_25")["order_id"]
    sess.fill_order(oid, price="0.08")
    rebuild_order_preparation(sess.preview, body=_body(sess))
    crest = next(p for p in sess.preview["prepared_orders"] if p["action"] == "hedge_close_rest")
    assert crest.get("ok")
    roid = sess.book.place_prepared(crest, hedge_action="hedge_close_rest")["order_id"]
    sess.fill_order(roid, price="0.11")
    assert sess.book.short_qty == Decimal("0")


def test_scenario_04_rehedge_from_zero(p5c_env):
    """#4 Re-Hedge 0 → 50."""
    snap = fixture_snapshot(symbol="DOGEUSDT", planned_q0=Decimal("100"), variant="B", long_qty=Decimal("100"), short_qty=Decimal("0"))
    q = resolve_action_qty(hedge_action="re_hedge_50", trigger_direction="down", snap=snap)
    assert q.ok and q.qty == Decimal("50")


def test_scenario_05_rehedge_from_25(p5c_env):
    """#5 Re-Hedge 25 → 50."""
    snap = fixture_snapshot(symbol="DOGEUSDT", planned_q0=Decimal("100"), variant="B", long_qty=Decimal("100"), short_qty=Decimal("25"))
    q = resolve_action_qty(hedge_action="re_hedge_50", trigger_direction="down", snap=snap)
    assert q.ok and q.qty == Decimal("25")


def test_scenario_close_rest_requires_confirmed_fill_not_only_short_lt_half(p5c_env):
    """Close rest blocked when short&lt;50% but first Close-25 fill not proven."""
    snap = fixture_snapshot(
        symbol="DOGEUSDT",
        planned_q0=Decimal("100"),
        variant="B",
        long_qty=Decimal("100"),
        short_qty=Decimal("25"),
        hedge_close_25_fill_confirmed=False,
    )
    q = resolve_action_qty(hedge_action="hedge_close_rest", trigger_direction="up", snap=snap)
    assert not q.ok and q.error == "first_close_25_required"


def test_scenario_06_add_line_placeable(p5c_env):
    """#6 New action line → placeable order."""
    sess, _ = _sess(p5c_env)
    sess.book.long_qty = Decimal("100")
    sess.book.short_qty = Decimal("0")
    out = sess.add_action_line(hedge_action="re_hedge_50", trigger_price="0.084", trigger_direction="down")
    prep = next(p for p in sess.preview["prepared_orders"] if p.get("live_line_ref") == out["line"]["live_line_ref"])
    assert prep.get("ok")


def test_scenario_07_drag_cancel_replace(p5c_env):
    """#7 Active line move → cancel and replace."""
    sess, prep = _sess(p5c_env)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    line = next(l for l in prep["preview"]["action_lines"] if l["hedge_action"] == "hedge_open_50")
    hop = next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50")
    oid = sess.book.place_prepared(hop, hedge_action="hedge_open_50")["order_id"]
    out = sess.execute_hedge_line_cr(line_ref=line["live_line_ref"], new_trigger="0.088", existing_order_id=oid, sim_drawing_id=None)
    assert out.get("ok") is True
    assert out.get("replacement", {}).get("ok") is True


def test_scenario_08_delete_line_cancels_order(p5c_env):
    """#8 Delete active line → cancel order."""
    sess, _ = _sess(p5c_env)
    sess.book.long_qty = Decimal("100")
    sess.book.short_qty = Decimal("0")
    out = sess.add_action_line(hedge_action="re_hedge_50", trigger_price="0.084", trigger_direction="down")
    prep = next(p for p in sess.preview["prepared_orders"] if p.get("live_line_ref") == out["line"]["live_line_ref"])
    placed = sess.book.place_prepared(prep, hedge_action="re_hedge_50")
    del_out = sess.delete_action_line(live_line_ref=out["line"]["live_line_ref"], order_id=placed["order_id"])
    assert del_out["ok"]
    assert sess.book.orders[placed["order_id"]]["status"] == "Cancelled"


def test_scenario_09_deleted_line_persists_reload(p5c_env):
    """#9 Deleted line stays deleted after restart."""
    sess, prep = _sess(p5c_env)
    out = sess.add_action_line(hedge_action="re_hedge_50", trigger_price="0.084", trigger_direction="down")
    ref = out["line"]["live_line_ref"]
    sess.delete_action_line(live_line_ref=ref)
    reloaded = LiveMockSession.load(symbol="DOGEUSDT", live_setup_id=sess.live_setup_id, preview=prep["preview"])
    assert not any(l.get("live_line_ref") == ref for l in reloaded.preview.get("action_lines") or [])


def test_scenario_10_plain_hline_no_hlm_order(p5c_env, tmp_path, monkeypatch):
    """#10 Plain horizontal line without HLM assignment → no order."""
    import research_charts.workspace_session as ws_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod

    ud = tmp_path / "ud_plain"
    ud.mkdir(parents=True)
    preview = tmp_path / "live_preview_plain"
    mock_exec = tmp_path / "mock_exec_plain"
    preview.mkdir(parents=True)
    mock_exec.mkdir(parents=True)
    sym = "XRPUSDT"
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_MOCK_EXEC_DATA_DIR", str(mock_exec))
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    prime_instrument_cache(sym, {**_DOGE, "symbol": sym})
    ws = reset_workspace_for_tests()
    drow = ws._trp["make_hline"](symbol=sym, price=0.05, created_on_timeframe="5m")
    ws.drawings.add_drawing(drow)
    with pytest.raises(HlmHedgeValidationError, match="no hedge action hlines"):
        live_prepare(
            ws,
            {"symbol": sym, "planned_long_qty": "100", "readiness_variant": "B", "force_refresh": True},
        )


def test_scenario_15_fallback_on_replace_reject(p5c_env):
    """#15 Normal order error → DL-008 fallback plan on rejected replace."""
    sess, prep = _sess(p5c_env)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    hop = next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50")
    hoid = sess.book.place_prepared(hop, hedge_action="hedge_open_50")["order_id"]
    sess.fill_order(hoid, price="0.09")
    sess.book.reject_next_replacement = True
    out = sess.execute_exit_line_cr(leg="long_tp", new_price="0.093")
    assert out.get("ok") is False or out.get("replacement", {}).get("error") == "replace_rejected"


def test_scenario_16_emergency_hedge_gap_only(p5c_env):
    """#16 Emergency hedge opens only missing short."""
    sess, _ = _sess(p5c_env)
    sess.book.long_qty = Decimal("100")
    sess.book.short_qty = Decimal("30")
    before = sess.book.short_qty
    out = sess.run_emergency_hedge()
    assert out.get("ok") is True
    assert sess.book.short_qty - before == Decimal("70")


def test_scenario_17_emergency_lock_cancels_setup_orders(p5c_env):
    """#17 Emergency 100:100 → cancel setup incl. TP/SL."""
    sess, _ = _sess(p5c_env)
    sess.book.long_qty = Decimal("100")
    sess.book.short_qty = Decimal("100")
    oid = sess.book.place_prepared(
        {"ok": True, "body": {"qty": "10", "side": "Sell", "triggerPrice": "0.1"}, "order_link_id": setup_order_link_id(sess.base_setup_id, "hedge-open-50")},
        hedge_action="hedge_open_50",
    )["order_id"]
    sess.book.place_trading_stop(
        "long_tp",
        {
            "ok": True,
            "body": {"takeProfit": "0.12"},
            "order_link_id": setup_order_link_id(sess.base_setup_id, "long-tp"),
        },
    )
    out = sess.run_emergency_lock()
    assert out.get("status") == "locked_100_100"
    assert sess.book.orders[oid]["status"] == "Cancelled"
    assert sess.book.active_trading_stop("long_tp") is None


def test_scenario_18_emergency_lock_persists(p5c_env):
    """#18 Emergency lock survives reload."""
    sess, prep = _sess(p5c_env)
    sess.book.long_qty = Decimal("100")
    sess.book.short_qty = Decimal("100")
    sess.run_emergency_lock()
    reloaded = LiveMockSession.load(symbol="DOGEUSDT", live_setup_id=sess.live_setup_id, preview=prep["preview"])
    assert reloaded.emergency_lock is True


def test_scenario_19_emergency_close_zeros_both(p5c_env):
    """#19 Emergency hedge rejected → close both."""
    sess, _ = _sess(p5c_env)
    sess.book.long_qty = Decimal("100")
    sess.book.short_qty = Decimal("40")
    out = sess.run_emergency_close()
    assert out.get("ok") is True
    assert sess.book.long_qty == Decimal("0")
    assert sess.book.short_qty == Decimal("0")


def test_scenario_21_foreign_cancel_blocked(p5c_env):
    """#21 Foreign bot cancel HLM order → blocked (scope)."""
    sess, _ = _sess(p5c_env)
    foreign = setup_order_link_id("other-bot", "hedge-open-50")
    fid = "foreign-order-1"
    sess.book.orders[fid] = {
        "order_id": fid,
        "status": "New",
        "symbol": "DOGEUSDT",
        "ws_order_link_id": foreign,
        "qty": "1",
        "side": "Sell",
        "position_idx": 2,
    }
    cancel_all_setup_orders(sess.book, sess.base_setup_id)
    assert sess.book.orders[fid]["status"] == "New"


def test_scenario_22_hlm_foreign_order_blocked(p5c_env):
    """#22 HLM cannot treat foreign orderLinkId as owned."""
    out = assert_foreign_order_blocked("hlm-setup:other-bot:hedge-open-50", "hlm-doge")
    assert out["blocked"] is True
    own = classify_event_ownership(
        order_link_id="mlb-foreign-order",
        symbol="DOGEUSDT",
        active_setups={"DOGEUSDT": "hlm-doge"},
    )
    assert own["ownership"] == "quarantine"


def test_mock_state_api_confirmed_orders(p5c_env):
    """Browser/API: mock state returns confirmed order rows."""
    sess, _ = _sess(p5c_env)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    payload = live_mock_state({"symbol": "DOGEUSDT"})
    assert payload["actual_exchange_writes"] == 0
    assert any(o.get("status") == "Filled" for o in payload.get("mock_orders") or [])


def test_start_real_still_blocked(p5c_env):
    assert live_start({"symbol": "DOGEUSDT"}).get("blocked") is True