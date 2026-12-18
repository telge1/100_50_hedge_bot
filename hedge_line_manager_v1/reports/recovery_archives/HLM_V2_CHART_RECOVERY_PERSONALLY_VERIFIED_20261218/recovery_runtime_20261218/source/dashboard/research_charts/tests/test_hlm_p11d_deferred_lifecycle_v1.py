"""HLM-LIVE-P11D — deferred lifecycle tests D–I + golden (mock exchange only)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_mock_session_v1 import LiveMockSession, open_mock_session
from research_charts.hlm_live_service_v1 import (
    live_mock_fill,
    live_mock_line_add,
    live_mock_line_delete,
    live_mock_start,
    live_prepare,
    live_update,
)
from research_charts.hlm_manual_sim_service_v1 import sim_entry_cancel

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def p11d_env(monkeypatch, tmp_path):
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


@pytest.fixture
def p11d_env_no_close_rest(monkeypatch, tmp_path):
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
        ("re_hedge_50", 0.085, "down"),
    ]:
        drow = ws._trp["make_hline"](symbol="DOGEUSDT", price=px, created_on_timeframe="5m")
        ws.drawings.add_drawing(drow)
        assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=d)
    return ws


def _prep_limit_400(ws):
    return live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "400",
            "entry_type": "Limit",
            "limit_price": "0.055",
            "readiness_variant": "B",
        },
    )


def _start(ws):
    prep = _prep_limit_400(ws)
    sid = prep["preview"]["live_setup_id"]
    st = live_mock_start({"symbol": "DOGEUSDT"})
    return prep, sid, st


def _open(sym: str, sid: str, prep: dict | None = None):
    preview = (prep or {}).get("preview") if prep else None
    if preview is not None:
        return LiveMockSession.load(symbol=sym, live_setup_id=sid, preview=preview)
    return open_mock_session(sym, sid)


def _orders(sess, hedge_action: str, *, open_only: bool = True):
    rows = [o for o in sess.book.orders.values() if o.get("hedge_action") == hedge_action]
    if open_only:
        rows = [o for o in rows if o.get("status") in ("New", "Created", "PartiallyFilled")]
    return rows


def _fill_action(sess, hedge_action: str, price: str, **kw):
    rows = _orders(sess, hedge_action)
    assert len(rows) == 1, f"expected one open {hedge_action}, got {len(rows)}"
    return sess.fill_order(rows[0]["order_id"], price=price, **kw)


def _fill_entry_partial(sess, qty: str, price: str = "0.055"):
    rows = _orders(sess, "main_long_open")
    if not rows:
        rows = [o for o in sess.book.orders.values() if o.get("hedge_action") == "main_long_open"]
    oid = rows[0]["order_id"]
    return sess.fill_order(oid, price=price, qty=Decimal(qty))


def test_d_full_hedge_cycle_and_rehedge(p11d_env):
    """D — hedge cycle + re-hedge from 25 % and 0 % (auto deferred only)."""
    prep, sid, st = _start(p11d_env)
    entry_oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": entry_oid, "fill_price": "0.055"})
    sess = _open("DOGEUSDT", sid, prep)
    assert sess.book.long_qty == Decimal("400")
    assert len(_orders(sess, "hedge_open_50")) == 1
    assert not _orders(sess, "re_hedge_50")

    _fill_action(sess, "hedge_open_50", "0.09")
    assert sess.book.short_qty == Decimal("200")
    assert len(_orders(sess, "hedge_close_25")) == 1

    _fill_action(sess, "hedge_close_25", "0.11")
    assert sess.book.short_qty == Decimal("100")
    assert len(_orders(sess, "hedge_close_rest")) == 1

    _fill_action(sess, "hedge_close_rest", "0.12")
    assert sess.book.short_qty == Decimal("0")
    assert len(_orders(sess, "re_hedge_50")) == 1
    re_rows = _orders(sess, "re_hedge_50")
    assert Decimal(str(re_rows[0]["qty"])) == Decimal("200")

    _fill_action(sess, "re_hedge_50", "0.085")
    assert sess.book.short_qty == Decimal("200")
    assert sum(1 for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_open_50") == 1


def test_d_rehedge_from_25_percent(p11d_env_no_close_rest):
    """D — re-hedge 25 % → 50 % when close-rest line is not in the setup."""
    prep, sid, st = _start(p11d_env_no_close_rest)
    entry_oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": entry_oid, "fill_price": "0.055"})
    sess = _open("DOGEUSDT", sid, prep)
    _fill_action(sess, "hedge_open_50", "0.09")
    _fill_action(sess, "hedge_close_25", "0.11")
    assert sess.book.short_qty == Decimal("100")
    assert len(_orders(sess, "re_hedge_50")) == 1
    assert Decimal(str(_orders(sess, "re_hedge_50")[0]["qty"])) == Decimal("100")
    _fill_action(sess, "re_hedge_50", "0.085")
    assert sess.book.short_qty == Decimal("200")


def test_e_partial_entry_hedge_sizing(p11d_env):
    """E — partial limit entry caps hedge to actual long, no duplicate hedge orders."""
    prep, sid, st = _start(p11d_env)
    entry_oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": entry_oid, "fill_price": "0.055", "fill_qty": "200"})
    sess = _open("DOGEUSDT", sid, prep)
    assert sess.book.long_qty == Decimal("200")
    hedge = _orders(sess, "hedge_open_50")
    assert len(hedge) == 1
    assert Decimal(str(hedge[0]["qty"])) == Decimal("100")
    assert sess.book.short_qty == Decimal("0")

    _fill_entry_partial(sess, "200")
    assert sess.book.long_qty == Decimal("400")
    assert len(_orders(sess, "hedge_open_50")) == 1


def test_f_limit_entry_ui_cancel_replace(p11d_env):
    """F — live_prepare → live_mock_start → live_update (CR) → sim_entry_cancel."""
    prep, sid, st = _start(p11d_env)
    old_oid = st["placed_orders"][0]["order_id"]
    sess = _open("DOGEUSDT", sid, prep)
    upd = live_update(
        p11d_env,
        {"symbol": "DOGEUSDT", "limit_price": "0.054", "entry_type": "Limit", "planned_long_qty": "400"},
    )
    assert upd.get("entry_replace", {}).get("ok") is True
    sess = _open("DOGEUSDT", sid, prep)
    assert sess.book.orders[old_oid]["status"] == "Cancelled"
    new_rows = _orders(sess, "main_long_open")
    assert len(new_rows) == 1
    assert new_rows[0]["order_id"] != old_oid

    cancel = sim_entry_cancel(p11d_env, {"symbol": "DOGEUSDT"})
    assert cancel.get("real_entry_cancel", {}).get("entry_cancelled") is True
    sess = _open("DOGEUSDT", sid, prep)
    assert not _orders(sess, "main_long_open")
    sess2 = _open("DOGEUSDT", sid, prep)
    with pytest.raises(ValueError, match="fill_on_cancelled"):
        sess2.fill_order(old_oid, price="0.054")
    assert not _orders(sess2, "hedge_open_50")


def test_g_deferred_line_add_delete_no_resubmit(p11d_env):
    """G — deleted deferred line must not auto-place after entry fill."""
    prep, sid, st = _start(p11d_env)
    added = live_mock_line_add(
        {
            "symbol": "DOGEUSDT",
            "hedge_action": "re_hedge_50",
            "trigger_price": "0.084",
            "trigger_direction": "down",
        }
    )
    ref = added["line"]["live_line_ref"]
    live_mock_line_delete({"symbol": "DOGEUSDT", "live_line_ref": ref})
    entry_oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": entry_oid, "fill_price": "0.055"})
    sess = _open("DOGEUSDT", sid, prep)
    assert not any(o.get("hedge_action") == "re_hedge_50" for o in sess.book.orders.values())


def test_h_dedupe_races_and_unknown_status(p11d_env):
    """H — duplicate fills, deferred ticks, cancel/fill race."""
    prep, sid, st = _start(p11d_env)
    oid = st["placed_orders"][0]["order_id"]
    fr1 = live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid, "fill_price": "0.055"})
    sess = _open("DOGEUSDT", sid, prep)
    n1 = len(_orders(sess, "hedge_open_50"))
    fr2 = sess._run_mock_deferred(body=sess._mock_rebuild_body())
    sess._run_mock_deferred(body=sess._mock_rebuild_body())
    assert len(_orders(sess, "hedge_open_50")) == n1
    assert fr1.get("deferred_submit") or fr2.get("placed") is not None

    _fill_action(sess, "hedge_open_50", "0.09")
    line = next(l for l in sess.preview["action_lines"] if l["hedge_action"] == "hedge_close_25")
    hrows = [o for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_close_25"]
    hoid = hrows[0]["order_id"]
    sess.book.mark_canceling(hoid)
    out = sess.execute_hedge_line_cr(
        line_ref=line["live_line_ref"],
        new_trigger="0.112",
        existing_order_id=hoid,
        sim_drawing_id=None,
    )
    assert out.get("ok") is True
    assert len([o for o in sess.book.orders.values() if o.get("hedge_action") == "hedge_close_25" and o["status"] != "Cancelled"]) == 1


def test_i_restart_recovery_no_duplicate_submit(p11d_env):
    """I — reload mock session with open orders; deferred must stay idempotent."""
    prep, sid, st = _start(p11d_env)
    sess = _open("DOGEUSDT", sid)
    oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid, "fill_price": "0.055"})
    n_hedge = len(_orders(sess, "hedge_open_50"))
    sess._persist()
    reloaded = LiveMockSession.load(symbol="DOGEUSDT", live_setup_id=sid, preview=prep["preview"])
    assert reloaded._order_map.get(LIVE_ENTRY_REF)
    before = len(reloaded.book.orders)
    reloaded._run_mock_deferred(body=reloaded._mock_rebuild_body())
    assert len(_orders(reloaded, "hedge_open_50")) == n_hedge
    assert len(reloaded.book.orders) == before


def test_golden_lifecycle_q0_400_limit(p11d_env):
    """Golden — limit wait → fills → auto chain with combined BE + exit sync."""
    prep, sid, st = _start(p11d_env)
    entry_oid = st["placed_orders"][0]["order_id"]
    fr = live_mock_fill({"symbol": "DOGEUSDT", "order_id": entry_oid, "fill_price": "0.055"})
    sess = _open("DOGEUSDT", sid, prep)
    assert _orders(sess, "hedge_open_50")
    assert fr.get("combined_be") is not None
    assert fr.get("dynamic_exit_sync", {}).get("ok") is True

    _fill_action(sess, "hedge_open_50", "0.09")
    fr2 = _fill_action(sess, "hedge_close_25", "0.11")
    assert fr2.get("combined_be") is not None

    _fill_action(sess, "hedge_close_rest", "0.12")
    assert sess.book.short_qty == Decimal("0")
    assert len(_orders(sess, "re_hedge_50")) == 1