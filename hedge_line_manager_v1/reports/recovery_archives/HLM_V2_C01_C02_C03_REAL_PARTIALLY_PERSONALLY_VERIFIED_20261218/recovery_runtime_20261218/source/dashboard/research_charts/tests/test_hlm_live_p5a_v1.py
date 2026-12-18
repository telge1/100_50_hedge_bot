"""HLM LIVE-P5A — exit mock book, golden worker replay, races, recovery."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_combined_be_v1 import compute_combined_be
from research_charts.hlm_exit_decisions_v1 import dl007_be_tick_exit_prices
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_mock_golden_v1 import compare_accounting_to_golden, ws_payloads_from_ledger_fill
from research_charts.hlm_live_mock_invariants_v1 import check_mock_book_invariants
from research_charts.hlm_live_mock_session_v1 import LiveMockSession, open_mock_session
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_service_v1 import live_prepare, live_start
from research_charts.hlm_setup_ledger_v1 import replay_ledger, replay_ledger_prefix
from research_charts.hlm_simulation_accounting_v1 import fixture_doge_cycle_b
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def p5_env(monkeypatch, tmp_path):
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
    ws = reset_workspace_for_tests()
    for act, px, d in (("hedge_open_50", 0.09, "down"), ("hedge_close_25", 0.11, "up")):
        drow = ws._trp["make_hline"](symbol="DOGEUSDT", price=px, created_on_timeframe="5m")
        ws.drawings.add_drawing(drow)
        assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=d)
    return ws


def _prep(ws):
    return live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "100", "readiness_variant": "B"})


def test_dl007_exit_tick_rule(p5_env):
    fills = fixture_doge_cycle_b(setup_id="hlm-golden")
    acct = replay_ledger(fills[:2], hedge_setup_id="hlm-golden", symbol="DOGEUSDT", data_source="MOCK")
    be = compute_combined_be(acct, None, calculated_at="mock")
    assert be.price is not None
    dl007 = dl007_be_tick_exit_prices("DOGEUSDT", be.price, {"symbol": "DOGEUSDT", "accounting": acct.to_dict()})
    assert dl007.get("ok") is True
    tick = Decimal(dl007["tick_size"])
    center = Decimal(dl007["center_be_tradeable"])
    assert Decimal(dl007["long_tp_price"]) == center + tick or abs(Decimal(dl007["long_tp_price"]) - (center + tick)) <= tick
    assert Decimal(dl007["short_sl_price"]) <= center


def test_dynamic_exit_mock_book_placement(p5_env):
    prep = _prep(p5_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    hprep = next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50")
    hoid = sess.book.place_prepared(hprep, hedge_action="hedge_open_50")["order_id"]
    out = sess.fill_order(hoid, price="0.09")
    assert out["dynamic_exit_sync"]["ok"] is True
    assert sess.book.active_trading_stop("long_tp")
    assert sess.book.active_trading_stop("short_sl")
    inv = check_mock_book_invariants(book=sess.book, setup_id=sess.base_setup_id, symbol="DOGEUSDT")
    assert inv["ok"] is True


def test_exit_drag_long_tp_and_short_sl(p5_env):
    prep = _prep(p5_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    hoid = sess.book.place_prepared(
        next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50"),
        hedge_action="hedge_open_50",
    )["order_id"]
    sess.fill_order(hoid, price="0.09")
    tp_drag = sess.execute_exit_line_cr(leg="long_tp", new_price="0.095")
    assert tp_drag.get("ok") is True
    assert Decimal(tp_drag["replacement"]["price"]) == Decimal("0.095")
    sl_drag = sess.execute_exit_line_cr(leg="short_sl", new_price="0.088")
    assert sl_drag.get("ok") is True


def test_golden_worker_accounting_replay(p5_env):
    setup_id = "hlm-golden-cycle"
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": f"{setup_id}-live",
        "revision": 1,
        "execution_locked": True,
        "strategy": {"planned_long_qty": "10000"},
    }
    sess = LiveMockSession(symbol="DOGEUSDT", live_setup_id=f"{setup_id}-live", preview=preview)
    fills = sorted(fixture_doge_cycle_b(setup_id=setup_id), key=lambda f: (f.timestamp, f.execution_id))
    for i, fill in enumerate(fills, start=1):
        fast, full = ws_payloads_from_ledger_fill(fill, setup_id=setup_id)
        sess.ingest_golden_ws_fill(fast, full)
        golden = replay_ledger_prefix(fills, hedge_setup_id=setup_id, symbol="DOGEUSDT", through_step=i)
        st = sess.engine.ensure_setup("DOGEUSDT", setup_id)
        cmp = compare_accounting_to_golden(st.accounting.to_dict(), golden)
        assert cmp["ok"], cmp["mismatches"]


def test_golden_final_close_short_sl_removed(p5_env):
    setup_id = "hlm-golden-close"
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": f"{setup_id}-live",
        "revision": 1,
        "execution_locked": True,
        "strategy": {"planned_long_qty": "10000"},
    }
    sess = LiveMockSession(symbol="DOGEUSDT", live_setup_id=f"{setup_id}-live", preview=preview)
    fills = fixture_doge_cycle_b(setup_id=setup_id)
    for fill in fills:
        fast, full = ws_payloads_from_ledger_fill(fill, setup_id=setup_id)
        sess.ingest_golden_ws_fill(fast, full)
    assert sess.book.short_qty == Decimal("0")
    assert sess.book.active_trading_stop("short_sl") is None
    inv = check_mock_book_invariants(book=sess.book, setup_id=setup_id, symbol="DOGEUSDT")
    assert inv["ok"] is True


def test_hedge_cancel_fill_race_blocks_replace(p5_env):
    prep = _prep(p5_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    hoid = sess.book.place_prepared(
        next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50"),
        hedge_action="hedge_open_50",
    )["order_id"]
    sess.book.mark_canceling(hoid)
    sess.fill_order(hoid, price="0.09")
    line = next(l for l in prep["preview"]["action_lines"] if l.get("hedge_action") == "hedge_open_50")
    out = sess.execute_hedge_line_cr(
        line_ref=line["live_line_ref"],
        new_trigger="0.088",
        existing_order_id=hoid,
        sim_drawing_id=None,
    )
    assert out.get("blocked") is True


def test_replace_rejected_documents_state(p5_env):
    prep = _prep(p5_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    hoid = sess.book.place_prepared(
        next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50"),
        hedge_action="hedge_open_50",
    )["order_id"]
    sess.fill_order(hoid, price="0.09")
    sess.book.reject_next_replacement = True
    out = sess.execute_exit_line_cr(leg="long_tp", new_price="0.093")
    assert out.get("ok") is False or out.get("replacement", {}).get("error") == "replace_rejected"


def test_worker_pause_resume_recovery(p5_env):
    prep = _prep(p5_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    sess.pause_mock_worker()
    reloaded = LiveMockSession.load(symbol="DOGEUSDT", live_setup_id=sid, preview=prep["preview"])
    assert reloaded.worker_paused is True
    res = reloaded.resume_mock_worker()
    assert res.get("ok") is True
    assert res["reconcile"].get("ok") is True


def test_manual_exit_cleared_after_fill(p5_env):
    prep = _prep(p5_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    hoid = sess.book.place_prepared(
        next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50"),
        hedge_action="hedge_open_50",
    )["order_id"]
    sess.fill_order(hoid, price="0.09")
    sess.execute_exit_line_cr(leg="long_tp", new_price="0.094")
    assert "long_tp" in sess.manual_exit_overrides
    rebuild_order_preparation(
        sess.preview,
        body={
            "readiness_variant": "B",
            "mock_long_qty": sess.book.long_qty,
            "mock_short_qty": sess.book.short_qty,
        },
    )
    close_prep = next(
        p for p in sess.preview["prepared_orders"] if p.get("action") == "hedge_close_25" and p.get("ok")
    )
    coid = sess.book.place_prepared(close_prep, hedge_action="hedge_close_25")["order_id"]
    sess.fill_order(coid, price="0.11")
    assert not sess.manual_exit_overrides


def test_start_real_still_blocked(p5_env):
    assert live_start({"symbol": "DOGEUSDT"}).get("blocked") is True