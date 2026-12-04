"""HLM LIVE-P5B V1 user decisions — mock scenarios (KEEP IT SIMPLE)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_mock_emergency_v1 import assert_foreign_order_blocked
from research_charts.hlm_live_mock_session_v1 import LiveMockSession, open_mock_session
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_service_v1 import live_prepare, live_start
from research_charts.hlm_live_qty_state_v1 import resolve_action_qty
from research_charts.hlm_live_exchange_snapshot_v1 import fixture_snapshot
from research_charts.hlm_setup_ledger_v1 import replay_ledger_prefix
from research_charts.hlm_simulation_accounting_v1 import fixture_doge_cycle_b
from research_charts.hlm_live_mock_golden_v1 import compare_accounting_to_golden, ws_payloads_from_ledger_fill
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def p5b_env(monkeypatch, tmp_path):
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
    from research_charts.hlm_test_isolation_v1 import patch_hlm_registry_and_sim_lab, patch_workspace_user_data_paths

    patch_workspace_user_data_paths(monkeypatch, ud)
    patch_hlm_registry_and_sim_lab(monkeypatch, ud)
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


def _session(ws):
    prep = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "100", "readiness_variant": "B"})
    return open_mock_session("DOGEUSDT", prep["preview"]["live_setup_id"]), prep


def test_start_real_locked(p5b_env):
    assert live_start({"symbol": "DOGEUSDT"}).get("blocked") is True


def test_two_stage_close_50_25_0(p5b_env):
    sess, prep = _session(p5b_env)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    h = sess.book.place_prepared(
        next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50"),
        hedge_action="hedge_open_50",
    )
    sess.fill_order(h["order_id"], price="0.09")
    assert sess.book.short_qty == Decimal("50")
    rebuild_order_preparation(
        sess.preview,
        body={
            "readiness_variant": "B",
            "mock_long_qty": sess.book.long_qty,
            "mock_short_qty": sess.book.short_qty,
            "mock_close_25_confirmed": sess.book.hedge_close_25_fill_confirmed,
        },
    )
    c25 = next(p for p in sess.preview["prepared_orders"] if p["action"] == "hedge_close_25")
    assert c25.get("ok")
    oid = sess.book.place_prepared(c25, hedge_action="hedge_close_25")["order_id"]
    sess.fill_order(oid, price="0.08")
    assert sess.book.short_qty == Decimal("25")
    rebuild_order_preparation(
        sess.preview,
        body={
            "readiness_variant": "B",
            "mock_long_qty": sess.book.long_qty,
            "mock_short_qty": sess.book.short_qty,
            "mock_close_25_confirmed": sess.book.hedge_close_25_fill_confirmed,
        },
    )
    crest = next(p for p in sess.preview["prepared_orders"] if p["action"] == "hedge_close_rest")
    assert crest.get("ok")
    roid = sess.book.place_prepared(crest, hedge_action="hedge_close_rest")["order_id"]
    sess.fill_order(roid, price="0.11")
    assert sess.book.short_qty == Decimal("0")


def test_close_rest_blocked_at_50_percent(p5b_env):
    snap = fixture_snapshot(symbol="DOGEUSDT", planned_q0=Decimal("100"), variant="B", long_qty=Decimal("100"), short_qty=Decimal("50"))
    q = resolve_action_qty(hedge_action="hedge_close_rest", trigger_direction="up", snap=snap)
    assert not q.ok and q.error == "first_close_25_required"


def test_re_hedge_from_zero(p5b_env):
    snap = fixture_snapshot(symbol="DOGEUSDT", planned_q0=Decimal("100"), variant="B", long_qty=Decimal("100"), short_qty=Decimal("0"))
    q = resolve_action_qty(hedge_action="re_hedge_50", trigger_direction="down", snap=snap)
    assert q.ok and q.qty == Decimal("50")


def test_add_and_delete_line(p5b_env):
    sess, _ = _session(p5b_env)
    n0 = len(sess.preview["action_lines"])
    out = sess.add_action_line(hedge_action="re_hedge_50", trigger_price="0.084", trigger_direction="down")
    assert out["ok"] and len(sess.preview["action_lines"]) == n0 + 1
    ref = out["line"]["live_line_ref"]
    del_out = sess.delete_action_line(live_line_ref=ref)
    assert del_out["ok"] and del_out.get("no_auto_restore") is True
    assert not any(l.get("live_line_ref") == ref for l in sess.preview["action_lines"])


def test_emergency_lock_100_100(p5b_env):
    sess, _ = _session(p5b_env)
    sess.book.long_qty = Decimal("100")
    sess.book.short_qty = Decimal("100")
    st = sess.start_mock()
    sess.book.place_prepared(
        {"ok": True, "body": {"qty": "50", "side": "Sell"}, "order_link_id": "x"},
        hedge_action="hedge_open_50",
    )
    out = sess.run_emergency_lock()
    assert out.get("status") == "locked_100_100"
    assert sess.emergency_lock is True


def test_foreign_order_ownership_blocked():
    out = assert_foreign_order_blocked("hlm-setup:other-bot:hedge-open-50", "hlm-doge")
    assert out["blocked"] is True


def test_golden_worker_replay_six_fills_not_eleven(p5b_env):
    """Worker replay uses fixture_doge_cycle_b (6 fills); sim golden tests = 11 test cases."""
    setup_id = "hlm-p5b-golden"
    preview = {"symbol": "DOGEUSDT", "live_setup_id": f"{setup_id}-live", "revision": 1, "execution_locked": True, "strategy": {"planned_long_qty": "10000"}}
    sess = LiveMockSession(symbol="DOGEUSDT", live_setup_id=f"{setup_id}-live", preview=preview)
    fills = fixture_doge_cycle_b(setup_id=setup_id)
    assert len(fills) == 6
    for i, fill in enumerate(fills, start=1):
        fast, full = ws_payloads_from_ledger_fill(fill, setup_id=setup_id)
        sess.ingest_golden_ws_fill(fast, full)
        golden = replay_ledger_prefix(fills, hedge_setup_id=setup_id, symbol="DOGEUSDT", through_step=i)
        st = sess.engine.ensure_setup("DOGEUSDT", setup_id)
        assert compare_accounting_to_golden(st.accounting.to_dict(), golden)["ok"]