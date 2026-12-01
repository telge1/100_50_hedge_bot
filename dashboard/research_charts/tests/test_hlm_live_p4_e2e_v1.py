"""HLM LIVE-P4 mock execution worker integration (E2E)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_execution_store_v1 import load_session, resolve_mock_exec_dir
from research_charts.hlm_live_mock_exchange_adapter_v1 import MockExchangeBook
from research_charts.hlm_live_mock_session_v1 import LiveMockSession, open_mock_session
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_service_v1 import live_prepare, live_start
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_OPEN

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def p4_env(monkeypatch, tmp_path):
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
    specs = [
        ("hedge_open_50", 0.09, "down"),
        ("hedge_close_25", 0.11, "up"),
        ("re_hedge_50", 0.085, "down"),
    ]
    for act, px, d in specs:
        drow = ws._trp["make_hline"](symbol="DOGEUSDT", price=px, created_on_timeframe="5m")
        ws.drawings.add_drawing(drow)
        assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=d)
    return ws


def _prep(ws):
    return live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "100", "readiness_variant": "B"})


def test_start_real_still_blocked(p4_env):
    sj = live_start({"symbol": "DOGEUSDT"})
    assert sj.get("blocked") is True


def test_mock_start_long_fill_hedge_cycle(p4_env):
    prep = _prep(p4_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock(body={"readiness_variant": "B"})
    assert st.get("actual_exchange_writes") == 0
    assert st.get("placed_orders")
    long_oid = st["placed_orders"][0]["order_id"]
    fr = sess.fill_order(long_oid, price="0.06")
    assert fr["accounting"]["long_qty"] == "100"
    hedge_prep = next(p for p in prep["preview"]["prepared_orders"] if p.get("action") == "hedge_open_50")
    assert hedge_prep.get("ok") is True
    hedge_order = sess.book.place_prepared(hedge_prep, hedge_action="hedge_open_50")
    hf = sess.fill_order(hedge_order["order_id"], price="0.09")
    assert hf["accounting"]["short_qty"] == "50"
    assert hf["combined_be"] is not None
    assert hf.get("dynamic_exit_sync") and hf["dynamic_exit_sync"].get("ok") is True
    assert hf["trading_stops"].get("long_tp")


def test_close_25_and_re_hedge_qty(p4_env):
    prep = _prep(p4_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    hprep = next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50")
    hoid = sess.book.place_prepared(hprep, hedge_action="hedge_open_50")["order_id"]
    sess.fill_order(hoid, price="0.09")
    rebuild_order_preparation(
        sess.preview,
        body={
            "readiness_variant": "B",
            "mock_long_qty": sess.book.long_qty,
            "mock_short_qty": sess.book.short_qty,
        },
    )
    cprep = next(p for p in sess.preview["prepared_orders"] if p["action"] == "hedge_close_25")
    assert cprep.get("ok") is True
    coid = sess.book.place_prepared(cprep, hedge_action="hedge_close_25")["order_id"]
    sess.fill_order(coid, price="0.11")
    assert sess.book.short_qty == Decimal("25")
    rebuild_order_preparation(
        sess.preview,
        body={
            "readiness_variant": "B",
            "mock_long_qty": sess.book.long_qty,
            "mock_short_qty": sess.book.short_qty,
        },
    )
    rprep = next(p for p in sess.preview["prepared_orders"] if p["action"] == "re_hedge_50")
    assert rprep.get("ok") is True
    roid = sess.book.place_prepared(rprep, hedge_action="re_hedge_50")["order_id"]
    sess.fill_order(roid, price="0.085")
    assert sess.book.short_qty == Decimal("50")
    st2 = sess.engine.ensure_setup("DOGEUSDT", sid.replace("-live", ""))
    assert st2.accounting is not None


def test_hedge_drag_cr_mock(p4_env):
    prep = _prep(p4_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock()
    sess.fill_order(st["placed_orders"][0]["order_id"], price="0.06")
    hprep = next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50")
    hoid = sess.book.place_prepared(hprep, hedge_action="hedge_open_50")["order_id"]
    line = next(l for l in prep["preview"]["action_lines"] if l.get("hedge_action") == "hedge_open_50")
    out = sess.execute_hedge_line_cr(
        line_ref=line["live_line_ref"],
        sim_drawing_id=None,
        new_trigger="0.088",
        existing_order_id=hoid,
    )
    assert out.get("ok") is True
    assert out.get("replacement")
    assert out["actual_exchange_writes"] == 0


def test_cancel_fill_race_blocks(p4_env):
    prep = _prep(p4_env)
    sid = prep["preview"]["live_setup_id"]
    book = MockExchangeBook(symbol="DOGEUSDT", base_setup_id=sid.replace("-live", ""))
    hprep = next(p for p in prep["preview"]["prepared_orders"] if p["action"] == "hedge_open_50")
    hoid = book.place_prepared(hprep, hedge_action="hedge_open_50")["order_id"]
    book.cancel(hoid)
    with pytest.raises(ValueError, match="fill_on_cancelled"):
        book.fill(hoid)


def test_fast_full_dedupe_single_apply(p4_env):
    prep = _prep(p4_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock()
    oid = st["placed_orders"][0]["order_id"]
    fast, full = sess.book.fill(oid, price=Decimal("0.06"))
    sess.engine.ingest_ws_message(fast)
    sess.engine.ingest_ws_message(full)
    sess.engine.ingest_ws_message(fast)
    st = sess.engine.ensure_setup("DOGEUSDT", sid.replace("-live", ""))
    assert len(st.fills) == 1


def test_session_persistence_reload(p4_env):
    prep = _prep(p4_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    sess.start_mock()
    sess._persist()
    reloaded = LiveMockSession.load(symbol="DOGEUSDT", live_setup_id=sid, preview=prep["preview"])
    assert reloaded.book.mock_write_count >= 1
    saved = load_session("DOGEUSDT", sid, root=resolve_mock_exec_dir())
    assert saved.get("data_source") == "HLM_LIVE_MOCK"


def test_worker_ledger_action_mapping(p4_env):
    prep = _prep(p4_env)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock()
    oid = st["placed_orders"][0]["order_id"]
    sess.fill_order(oid, price="0.06")
    fills = sess.engine.ensure_setup("DOGEUSDT", sid.replace("-live", "")).fills
    assert fills and fills[0].action == MAIN_LONG_OPEN