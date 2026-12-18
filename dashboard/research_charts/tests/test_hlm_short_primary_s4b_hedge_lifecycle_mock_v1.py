"""S4B — SHORT primary LONG hedge lifecycle (mock only, scenarios A–K focused)."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_direction_config_v1 import SHORT_PRIMARY_NOT_IMPLEMENTED
from research_charts.hlm_execution_merge_v1 import apply_merged_to_ledger, raw_to_setup_fill
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_ACTIVE
from research_charts.hlm_hedge_schema_v1 import DIRECTION_DOWN, DIRECTION_UP
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_conditional_prepare_v1 import (
    prepare_line_order,
    prepare_long_hedge_sell_stop_close,
    prepare_partial_long_close,
)
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_live_mock_session_v1 import open_mock_session
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_service_v1 import live_prepare, live_start
from research_charts.hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir
from research_charts.hlm_live_rehedge_qty_v1 import initial_rehedge_qty
from research_charts.hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1
from research_charts.hlm_setup_actions_v1 import (
    HEDGE_CLOSE_25,
    HEDGE_CLOSE_REST,
    HEDGE_OPEN_50,
    MAIN_SHORT_OPEN,
    RE_HEDGE_50,
)
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, HlmSetupFill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_HEDGE_CLOSE_25, evaluate_trade_coordinator
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}
_Q0 = Decimal("400")
_REPO = Path(__file__).resolve().parents[4]


@pytest.fixture
def s4b_env(monkeypatch, tmp_path):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "s4b")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXEC_DATA_DIR", str(paths["real_exec"]))
    monkeypatch.setenv(
        "POOLS_OB_DELTA_BOT_ROOT",
        os.environ.get("POOLS_OB_DELTA_BOT_ROOT", str(_REPO / "pools+ob+delta_bot")),
    )
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    for act, px, d in (
        ("hedge_open_50", 0.11, DIRECTION_UP),
        ("hedge_close_25", 0.12, DIRECTION_UP),
        ("hedge_close_rest", 0.10, DIRECTION_DOWN),
        ("re_hedge_50", 0.13, DIRECTION_UP),
    ):
        drow = ws._trp["make_hline"](symbol="DOGEUSDT", price=px, created_on_timeframe="5m")
        ws.drawings.add_drawing(drow)
        assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=d)
    return ws, paths


def _prep_short(ws, **extra):
    from research_charts.hlm_live_entry_preparation_v1 import PREP_FULL_HEDGE
    from research_charts.hlm_live_store_v1 import resolve_live_preview_dir, save_preview
    from research_charts.hlm_live_transfer_v1 import collect_sim_hlines
    from research_charts.hlm_setup_registry_v1 import setup_id_for_symbol

    body = {
        "symbol": "DOGEUSDT",
        "planned_long_qty": format(_Q0, "f"),
        "readiness_variant": "B",
        "primary_side": "short",
        **extra,
    }
    out = live_prepare(ws, body)
    preview = out["preview"]
    if not preview.get("action_lines"):
        base = setup_id_for_symbol("DOGEUSDT")
        strat = dict(preview.get("strategy") or {})
        strat["preparation_mode"] = PREP_FULL_HEDGE
        preview["strategy"] = strat
        rows = collect_sim_hlines(ws, "DOGEUSDT", active_setup_id=base)
        preview["action_lines"] = [
            {
                "live_line_ref": f"test-{row['hedge_action']}",
                "sim_drawing_id": row["sim_drawing_id"],
                "hedge_action": row["hedge_action"],
                "trigger_direction": row["trigger_direction"],
                "trigger_price_raw": format(row["price"], "f"),
                "trigger_price_exchange": format(row["price"], "f"),
            }
            for row in rows
            if row.get("hedge_action")
            in ("hedge_open_50", "hedge_close_25", "hedge_close_rest", "re_hedge_50")
        ]
    rebuild_order_preparation(
        preview,
        body={
            **body,
            "exchange_snapshot": {
                "symbol": "DOGEUSDT",
                "data_source": "MOCK",
                "variant": "B",
                "long_qty": "0",
                "short_qty": format(_Q0, "f"),
                "planned_q0": format(_Q0, "f"),
                "open_orders": [],
                "last_price": "0.08",
                "mark_price": "0.08",
            },
        },
    )
    save_preview(preview, root=resolve_live_preview_dir())
    return out


def _snap(**kw) -> LiveExchangeSnapshot:
    base = dict(
        symbol="DOGEUSDT",
        data_source="MOCK",
        variant="B",
        long_qty=Decimal("0"),
        long_avg=None,
        short_avg=None,
        short_qty=_Q0,
        planned_q0=_Q0,
        open_orders=[],
        last_price=Decimal("0.09"),
        hedge_close_25_fill_confirmed=False,
    )
    base.update(kw)
    return LiveExchangeSnapshot(**base)


def _short_primary_session_to_hedge_filled(sess, prep) -> None:
    """SHORT 400 + LONG hedge 200 on mock book/worker."""
    from research_charts.hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir, save_real_session

    st = sess.start_mock(body={"readiness_variant": "B", "primary_side": "short"})
    entry_oid = st["placed_orders"][0]["order_id"]
    sess.fill_order(entry_oid, price="0.10")
    assert sess.book.short_qty == _Q0
    from research_charts.hlm_hedge_targets_v1 import initial_hedge_qty
    from research_charts.hlm_live_conditional_prepare_v1 import prepare_buy_stop_market_conditional

    sid = prep["preview"]["live_setup_id"]
    hedge_prep = prepare_buy_stop_market_conditional(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        live_line_ref="test-hedge_open_50",
        revision=int(prep["preview"].get("revision") or 1),
        hedge_action="hedge_open_50",
        trigger_price=Decimal("0.11"),
        trigger_direction=DIRECTION_UP,
        qty=initial_hedge_qty(_Q0),
    )
    hoid = sess.book.place_prepared(hedge_prep, hedge_action="hedge_open_50")["order_id"]
    sess.fill_order(hoid, price="0.11")
    assert sess.book.long_qty == Decimal("200")
    assert sess.book.short_qty == _Q0
    sid = prep["preview"]["live_setup_id"]
    doc = load_real_session("DOGEUSDT", sid, root=resolve_real_exec_dir()) or {}
    doc.update({"symbol": "DOGEUSDT", "live_setup_id": sid, "primary_side": "short"})
    save_real_session(doc, root=resolve_real_exec_dir())


def test_scenario_a_partial_hedge_tp_mock(s4b_env):
    ws, _ = s4b_env
    prep = _prep_short(ws)
    sess = open_mock_session("DOGEUSDT", prep["preview"]["live_setup_id"])
    _short_primary_session_to_hedge_filled(sess, prep)
    preview = prep["preview"]
    preview["primary_side"] = "short"
    snap = _snap(long_qty=Decimal("200"), short_qty=_Q0)
    line = next(l for l in preview["action_lines"] if l["hedge_action"] == "hedge_close_25")
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir, save_real_session

    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": preview["live_setup_id"],
            "primary_side": "short",
            "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_FILLED, "hedge_cum_filled_qty": "200"},
        },
        root=resolve_real_exec_dir(),
    )
    prep_tp = prepare_line_order(
        line=line,
        preview=preview,
        snap=snap,
        session_doc={"primary_side": "short"},
    )
    assert prep_tp.get("ok"), prep_tp
    body = prep_tp["body"]
    assert body["positionIdx"] == 1
    assert body.get("takeProfit")
    assert body.get("tpSize") == "100"
    placed = sess.book.place_trading_stop(prep_tp.get("leg") or "long_partial_tp", prep_tp)
    assert placed.get("ok")
    assert sess.book.long_qty == Decimal("200")
    fr = sess.fill_long_hedge_partial_tp_trading_stop(price="0.12", qty="100")
    assert fr.get("ok"), fr
    assert sess.book.short_qty == _Q0
    assert sess.book.long_qty == Decimal("100")
    assert Decimal(fr["accounting"]["long_qty"]) == Decimal("100")


def test_scenario_b_rehedge_payload_and_fill(s4b_env, monkeypatch):
    import time

    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    monkeypatch.setattr(
        "research_charts.hlm_live_conditional_prepare_v1.fetch_live_price_snapshot",
        lambda *a, **k: LivePriceSnapshot(
            symbol="DOGEUSDT",
            last_price=Decimal("0.09"),
            mark_price=Decimal("0.09"),
            source="TEST",
            fetched_at=time.time(),
        ),
    )
    ws, _ = s4b_env
    prep = _prep_short(ws)
    preview = prep["preview"]
    preview["primary_side"] = "short"
    snap = _snap(
        long_qty=Decimal("100"),
        short_qty=_Q0,
        hedge_close_25_fill_confirmed=True,
        last_price=Decimal("0.09"),
        mark_price=Decimal("0.09"),
    )
    line = {
        **next(l for l in preview["action_lines"] if l["hedge_action"] == "re_hedge_50"),
        "trigger_direction": DIRECTION_UP,
        "trigger_price_exchange": "0.50",
        "trigger_price_raw": "0.50",
    }
    out = prepare_line_order(
        line=line,
        preview=preview,
        snap=snap,
        session_doc={"primary_side": "short", "hedge_close_25_fill_confirmed": True},
    )
    assert out.get("ok"), out
    body = out["body"]
    assert body["side"] == "Buy" and body["positionIdx"] == 1
    assert int(body.get("triggerDirection") or 0) == 1
    sess = open_mock_session("DOGEUSDT", preview["live_setup_id"])
    _short_primary_session_to_hedge_filled(sess, prep)
    sess.book._reduce_long(Decimal("100"), Decimal("0.12"))
    sess.fill_long_hedge_partial_tp_trading_stop(price="0.12", qty="100")
    rh = sess.book.place_prepared(out, hedge_action="re_hedge_50")
    rrow = sess.book.orders[rh["order_id"]]
    rrow["ws_order_link_id"] = str(out.get("order_link_id") or rrow.get("ws_order_link_id") or "")
    sess.fill_order(rh["order_id"], price="0.13")
    assert sess.book.short_qty == _Q0
    assert sess.book.long_qty == Decimal("200")


def test_scenario_c_close_rest_payload_and_fill(s4b_env):
    ws, _ = s4b_env
    prep = _prep_short(ws)
    preview = prep["preview"]
    preview["primary_side"] = "short"
    snap = _snap(long_qty=Decimal("100"), short_qty=_Q0, hedge_close_25_fill_confirmed=True)
    line = next(l for l in preview["action_lines"] if l["hedge_action"] == "hedge_close_rest")
    out = prepare_line_order(
        line=line,
        preview=preview,
        snap=snap,
        session_doc={"primary_side": "short", "hedge_close_25_fill_confirmed": True},
    )
    assert out.get("ok"), out
    body = out["body"]
    assert body["side"] == "Sell" and body["positionIdx"] == 1
    assert body.get("reduceOnly") is True
    assert int(body.get("triggerDirection") or 0) == 2
    sess = open_mock_session("DOGEUSDT", preview["live_setup_id"])
    _short_primary_session_to_hedge_filled(sess, prep)
    tp_line = next(l for l in preview["action_lines"] if l["hedge_action"] == "hedge_close_25")
    tp_prep = prepare_line_order(
        line=tp_line,
        preview=preview,
        snap=_snap(long_qty=Decimal("200"), short_qty=_Q0),
        session_doc={"primary_side": "short"},
    )
    sess.book.place_trading_stop(tp_prep.get("leg") or "long_partial_tp", tp_prep)
    sess.fill_long_hedge_partial_tp_trading_stop(price="0.12", qty="100")
    cr = sess.book.place_prepared(out, hedge_action="hedge_close_rest")
    oid = cr["order_id"]
    row = sess.book.orders[oid]
    row["ws_order_link_id"] = str(out.get("order_link_id") or row.get("ws_order_link_id") or "")
    fr = sess.fill_order(oid, price="0.10", qty="100")
    assert sess.book.long_qty == Decimal("0")
    assert sess.book.short_qty == _Q0
    assert any(t.get("applied") == "applied" and t.get("action") == HEDGE_CLOSE_REST for t in _worker_fill_trace(fr))
    assert Decimal(fr["accounting"]["long_qty"]) == Decimal("0")


def test_scenario_e_ledger_hedge_close_short_primary():
    fills = [
        HlmSetupFill(
            hedge_setup_id="hlm-dogeusdt-x",
            symbol="DOGEUSDT",
            execution_id="e1",
            order_id="o1",
            order_link_id="lnk",
            timestamp="2026-01-01T00:00:00Z",
            side="Sell",
            position_idx=2,
            action=MAIN_SHORT_OPEN,
            qty=_Q0,
            fill_price=Decimal("0.10"),
            fee=None,
            fee_currency="USDT",
            data_source="TEST",
        ),
        HlmSetupFill(
            hedge_setup_id="hlm-dogeusdt-x",
            symbol="DOGEUSDT",
            execution_id="e2",
            order_id="o2",
            order_link_id="lnk2",
            timestamp="2026-01-01T00:00:01Z",
            side="Buy",
            position_idx=1,
            action="HEDGE_OPEN_50",
            qty=Decimal("200"),
            fill_price=Decimal("0.11"),
            fee=None,
            fee_currency="USDT",
            data_source="TEST",
        ),
        HlmSetupFill(
            hedge_setup_id="hlm-dogeusdt-x",
            symbol="DOGEUSDT",
            execution_id="e3",
            order_id="o3",
            order_link_id="lnk3",
            timestamp="2026-01-01T00:00:02Z",
            side="Sell",
            position_idx=1,
            action=HEDGE_CLOSE_25,
            qty=Decimal("100"),
            fill_price=Decimal("0.12"),
            fee=None,
            fee_currency="USDT",
            data_source="TEST",
        ),
    ]
    acct = replay_ledger(fills, hedge_setup_id="hlm-dogeusdt-x", symbol="DOGEUSDT")
    assert acct.short_qty == _Q0
    assert acct.long_qty == Decimal("100")


def test_scenario_g_long_regression_partial_tp_prep_unchanged():
    from research_charts.hlm_hedge_execution_v1 import _first_partial_tp_prep

    prep = _first_partial_tp_prep(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-x-live",
        live_line_ref="close-25",
        trigger_price=Decimal("0.11"),
        qty=Decimal("100"),
    )
    assert prep["body"]["positionIdx"] == 2
    assert prep["leg"] == "short_partial_tp"


def test_scenario_h_short_real_start_blocked(s4b_env, monkeypatch):
    ws, _ = s4b_env
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    prep = _prep_short(ws)
    blocked = live_start(
        {
            "symbol": "DOGEUSDT",
            "hedge_setup_id": prep["preview"]["live_setup_id"],
            "user_confirmed_real_start": True,
            "primary_side": "short",
        }
    )
    assert blocked.get("reason") == SHORT_PRIMARY_NOT_IMPLEMENTED
    assert int(blocked.get("actual_exchange_writes") or 0) == 0


def test_scenario_i_j_k_trigger_validation(s4b_env):
    ws, _ = s4b_env
    prep = _prep_short(ws)
    preview = prep["preview"]
    preview["primary_side"] = "short"
    sid = preview["live_setup_id"]
    tp = prepare_partial_long_close(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        live_line_ref="tp",
        revision=1,
        hedge_action="hedge_close_25",
        trigger_direction=DIRECTION_UP,
        trigger_price=Decimal("0.12"),
        qty=Decimal("100"),
    )
    assert tp.get("ok") and tp["body"]["positionIdx"] == 1
    bad_tp = prepare_partial_long_close(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        live_line_ref="tp",
        revision=1,
        hedge_action="hedge_close_25",
        trigger_direction=DIRECTION_DOWN,
        trigger_price=Decimal("0.11"),
        qty=Decimal("100"),
    )
    snap = _snap(long_qty=Decimal("200"), short_qty=_Q0)
    line = next(l for l in preview["action_lines"] if l["hedge_action"] == "hedge_close_25")
    line_bad = {**line, "trigger_direction": DIRECTION_DOWN}
    reject = prepare_line_order(line=line_bad, preview=preview, snap=snap, session_doc={"primary_side": "short"})
    assert not reject.get("ok")
    cr_ok = prepare_long_hedge_sell_stop_close(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        live_line_ref="cr",
        revision=1,
        hedge_action="hedge_close_rest",
        trigger_direction=DIRECTION_DOWN,
        trigger_price=Decimal("0.10"),
        qty=Decimal("100"),
    )
    assert cr_ok.get("ok") and cr_ok["body"]["triggerDirection"] == 2


def test_scenario_d_automatic_partial_tp_dispatch(s4b_env, monkeypatch):
    import research_charts.hlm_live_order_prepare_v1 as prep_mod

    ws, _ = s4b_env
    prep_out = _prep_short(ws)
    preview = prep_out["preview"]
    preview["primary_side"] = "short"
    session: dict = {
        "order_map": {},
        "primary_side": "short",
        "symbol": "DOGEUSDT",
        "live_setup_id": preview["live_setup_id"],
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "hedge_lifecycle_p1hfg": {
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "200",
            "hedge_target_qty": "200",
        },
    }
    monkeypatch.setattr(
        prep_mod,
        "exchange_snapshot_for_preview",
        lambda preview, body: LiveExchangeSnapshot(
            symbol="DOGEUSDT",
            data_source="TEST",
            variant="B",
            long_qty=Decimal("200"),
            long_avg=Decimal("0.11"),
            short_qty=_Q0,
            short_avg=Decimal("0.10"),
            planned_q0=_Q0,
            open_orders=[],
            last_price=Decimal("0.09"),
        ),
    )
    captured: dict = {}

    def _tp(**kw):
        captured["prep"] = kw["prep"]
        return {"ok": True, "actual_exchange_writes": 1}

    acc = MagicMock(long_qty=Decimal("200"), short_qty=_Q0)
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=preview["live_setup_id"],
        setup_id=preview["live_setup_id"].replace("-live", ""),
        preview=preview,
        session_doc=session,
        accounting=acc,
        submit_tp_fn=_tp,
    )
    assert out.get("lifecycle", {}).get("first_tp_done") is True
    p = captured["prep"]["body"]
    assert p["positionIdx"] == 1 and p["tpSize"] == "100"


def test_coordinator_s5_allows_partial_tp_short(s4b_env):
    ws, _ = s4b_env
    prep = _prep_short(ws)
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": prep["preview"]["live_setup_id"],
        "primary_side": "short",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "hedge_lifecycle_p1hfg": {
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "200",
            "hedge_target_qty": "200",
        },
        "accounting": {"long_qty": "200", "short_qty": "400"},
    }
    view = evaluate_trade_coordinator(
        session_doc=session,
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        accounting_long=Decimal("200"),
        accounting_short=_Q0,
        open_orders=[],
        preview=prep["preview"],
    )
    assert view.get("primary_next_action") == ACTION_HEDGE_CLOSE_25


def test_scenario_f_duplicate_fill_idempotent():
    from research_charts.hlm_execution_merge_v1 import ExecutionMergeBook, MergedExecution

    state = HlmAccountingState(
        hedge_setup_id="x",
        symbol="DOGEUSDT",
        original_main_position_qty=_Q0,
        long_qty=Decimal("200"),
        long_avg=Decimal("0.11"),
        short_qty=_Q0,
        short_avg=Decimal("0.10"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=0,
        ledger_revision="",
        data_source="TEST",
        accounting_status="ok",
    )
    book = ExecutionMergeBook()
    merged = MergedExecution(
        exec_id="dup1",
        symbol="DOGEUSDT",
        order_id="o1",
        order_link_id="lnk",
        qty=Decimal("100"),
        price=Decimal("0.12"),
        side="Sell",
        position_idx=1,
        full_seen=True,
    )
    seen: set[str] = set()
    s1 = apply_merged_to_ledger(
        book, merged, state=state, action=HEDGE_CLOSE_25, seen=seen, primary_side="short"
    )
    s2 = apply_merged_to_ledger(
        book, merged, state=state, action=HEDGE_CLOSE_25, seen=seen, primary_side="short"
    )
    assert s1 == "applied"
    assert s2 == "duplicate"
    assert state.long_qty == Decimal("100")


def _session_accounting(paths, sid: str) -> dict[str, str]:
    doc = load_real_session("DOGEUSDT", sid, root=paths["real_exec"]) or {}
    acct = doc.get("accounting") or {}
    return {
        "long_qty": str(acct.get("long_qty") or "0"),
        "short_qty": str(acct.get("short_qty") or "0"),
    }


def _worker_fill_trace(fr: dict) -> list[dict]:
    out = []
    for r in fr.get("worker_results") or []:
        own = r.get("ownership") or {}
        out.append(
            {
                "ownership": own.get("ownership"),
                "action": own.get("action"),
                "applied": r.get("applied"),
                "exec_id": r.get("exec_id"),
            }
        )
    return out


def _assert_three_way(sess, paths, sid: str, *, short_q: Decimal, long_q: Decimal) -> None:
    setup = sid.replace("-live", "")
    eng = sess.engine.ensure_setup("DOGEUSDT", setup)
    assert eng.accounting is not None
    assert sess.book.short_qty == short_q
    assert sess.book.long_qty == long_q
    assert eng.accounting.short_qty == short_q
    assert eng.accounting.long_qty == long_q
    sess_acct = _session_accounting(paths, sid)
    assert Decimal(sess_acct["short_qty"]) == short_q
    assert Decimal(sess_acct["long_qty"]) == long_q
    recon = sess.mock_reconcile()
    assert recon.get("ok") is True, recon
    assert recon.get("mismatches") == []


def _fill_line_conditional(sess, prep_out: dict, *, hedge_action: str, price: str, setup: str) -> list[dict]:
    link = str(prep_out.get("order_link_id") or "")
    owner = classify_event_ownership(order_link_id=link, symbol="DOGEUSDT", active_setups={"DOGEUSDT": setup})
    assert owner.get("ownership") == "accepted", owner
    placed = sess.book.place_prepared(prep_out, hedge_action=hedge_action)
    fr = sess.fill_order(placed["order_id"], price=price)
    trace = _worker_fill_trace(fr)
    assert any(t.get("applied") == "applied" and t.get("action") == owner.get("action") for t in trace), trace
    return trace


def test_s4b_final_check_a_e2e_rehedge_cycle(s4b_env, monkeypatch):
    """Authoritative SHORT mock: line-ref links, WS fills, book=ledger=session."""
    import time

    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    monkeypatch.setattr(
        "research_charts.hlm_live_conditional_prepare_v1.fetch_live_price_snapshot",
        lambda *a, **k: LivePriceSnapshot(
            symbol="DOGEUSDT",
            last_price=Decimal("0.09"),
            mark_price=Decimal("0.09"),
            source="TEST",
            fetched_at=time.time(),
        ),
    )
    ws, paths = s4b_env
    prep = _prep_short(ws)
    preview = prep["preview"]
    sid = preview["live_setup_id"]
    setup = sid.replace("-live", "")
    sess = open_mock_session("DOGEUSDT", sid)
    sess.preview.update(preview)

    st = sess.start_mock(body={"readiness_variant": "B", "primary_side": "short"})
    entry_oid = st["placed_orders"][0]["order_id"]
    entry_link = sess.book.orders[entry_oid]["ws_order_link_id"]
    assert classify_event_ownership(order_link_id=entry_link, symbol="DOGEUSDT", active_setups={"DOGEUSDT": setup})[
        "action"
    ] == MAIN_SHORT_OPEN
    sess.fill_order(entry_oid, price="0.10")
    _assert_three_way(sess, paths, sid, short_q=_Q0, long_q=Decimal("0"))

    ho_line = {
        **next(l for l in preview["action_lines"] if l["hedge_action"] == "hedge_open_50"),
        "trigger_direction": DIRECTION_UP,
        "trigger_price_exchange": "0.50",
        "trigger_price_raw": "0.50",
    }
    snap0 = _snap(long_qty=Decimal("0"), short_qty=_Q0)
    ho_prep = prepare_line_order(
        line=ho_line, preview=preview, snap=snap0, session_doc={"primary_side": "short"}
    )
    assert ho_prep.get("ok")
    _fill_line_conditional(sess, ho_prep, hedge_action="hedge_open_50", price="0.11", setup=setup)
    _assert_three_way(sess, paths, sid, short_q=_Q0, long_q=Decimal("200"))

    tp_line = next(l for l in preview["action_lines"] if l["hedge_action"] == "hedge_close_25")
    snap1 = _snap(long_qty=Decimal("200"), short_qty=_Q0)
    tp_prep = prepare_line_order(
        line=tp_line, preview=preview, snap=snap1, session_doc={"primary_side": "short"}
    )
    assert tp_prep.get("ok")
    tp_link = tp_prep["order_link_id"]
    assert classify_event_ownership(order_link_id=tp_link, symbol="DOGEUSDT", active_setups={"DOGEUSDT": setup})[
        "action"
    ] == HEDGE_CLOSE_25
    sess.book.place_trading_stop(tp_prep.get("leg") or "long_partial_tp", tp_prep)
    fr_tp = sess.fill_long_hedge_partial_tp_trading_stop(price="0.12", qty="100")
    assert any(t.get("applied") == "applied" for t in _worker_fill_trace(fr_tp))
    _assert_three_way(sess, paths, sid, short_q=_Q0, long_q=Decimal("100"))

    rh_line = {
        **next(l for l in preview["action_lines"] if l["hedge_action"] == "re_hedge_50"),
        "trigger_direction": DIRECTION_UP,
        "trigger_price_exchange": "0.50",
        "trigger_price_raw": "0.50",
    }
    snap2 = _snap(
        long_qty=Decimal("100"),
        short_qty=_Q0,
        hedge_close_25_fill_confirmed=True,
        last_price=Decimal("0.09"),
    )
    rh_prep = prepare_line_order(
        line=rh_line,
        preview=preview,
        snap=snap2,
        session_doc={"primary_side": "short", "hedge_close_25_fill_confirmed": True},
    )
    assert rh_prep.get("ok"), rh_prep
    assert rh_prep["body"]["side"] == "Buy"
    _fill_line_conditional(sess, rh_prep, hedge_action="re_hedge_50", price="0.13", setup=setup)

    _assert_three_way(sess, paths, sid, short_q=_Q0, long_q=Decimal("200"))

    coord = evaluate_trade_coordinator(
        session_doc={
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "primary_side": "short",
            "real_session_active": True,
            "entry_submit_status": "ORDER_CONFIRMED",
            "hedge_close_25_fill_confirmed": True,
            "hedge_lifecycle_p1hfg": {
                "hedge_state": HEDGE_FILLED,
                "hedge_cum_filled_qty": "200",
                "tp_state": "TP_FILLED",
                "first_tp_done": True,
            },
            "accounting": {"long_qty": "200", "short_qty": "400"},
        },
        symbol="DOGEUSDT",
        live_setup_id=sid,
        accounting_long=Decimal("200"),
        accounting_short=_Q0,
        open_orders=[],
        preview=preview,
    )
    assert coord.get("main_state") in ("S7_PARTIAL_TP_COMPLETE", "S8_HEDGE_CYCLE_ACTIVE")

    snap3 = _snap(long_qty=Decimal("200"), short_qty=_Q0, hedge_close_25_fill_confirmed=True)
    tp2 = prepare_line_order(
        line=tp_line, preview=preview, snap=snap3, session_doc={"primary_side": "short"}
    )
    sess.book.place_trading_stop(tp2.get("leg") or "long_partial_tp", tp2)
    sess.fill_long_hedge_partial_tp_trading_stop(price="0.12", qty="100")
    _assert_three_way(sess, paths, sid, short_q=_Q0, long_q=Decimal("100"))


def test_s4b_final_check_a_e2e_close_rest_branch(s4b_env, monkeypatch):
    import time

    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    monkeypatch.setattr(
        "research_charts.hlm_live_conditional_prepare_v1.fetch_live_price_snapshot",
        lambda *a, **k: LivePriceSnapshot(
            symbol="DOGEUSDT",
            last_price=Decimal("0.09"),
            mark_price=Decimal("0.09"),
            source="TEST",
            fetched_at=time.time(),
        ),
    )
    ws, paths = s4b_env
    prep = _prep_short(ws)
    preview = prep["preview"]
    sid = preview["live_setup_id"]
    setup = sid.replace("-live", "")
    sess = open_mock_session("DOGEUSDT", sid)
    sess.preview.update(preview)
    arm = sess.start_mock(body={"readiness_variant": "B", "primary_side": "short"})
    sess.fill_order(arm["placed_orders"][0]["order_id"], price="0.10")

    ho_line = {
        **next(l for l in preview["action_lines"] if l["hedge_action"] == "hedge_open_50"),
        "trigger_direction": DIRECTION_UP,
        "trigger_price_exchange": "0.50",
        "trigger_price_raw": "0.50",
    }
    ho_prep = prepare_line_order(
        line=ho_line,
        preview=preview,
        snap=_snap(long_qty=Decimal("0"), short_qty=_Q0),
        session_doc={"primary_side": "short"},
    )
    _fill_line_conditional(sess, ho_prep, hedge_action="hedge_open_50", price="0.11", setup=setup)

    tp_line = next(l for l in preview["action_lines"] if l["hedge_action"] == "hedge_close_25")
    tp_prep = prepare_line_order(
        line=tp_line,
        preview=preview,
        snap=_snap(long_qty=Decimal("200"), short_qty=_Q0),
        session_doc={"primary_side": "short"},
    )
    sess.book.place_trading_stop(tp_prep.get("leg") or "long_partial_tp", tp_prep)
    sess.fill_long_hedge_partial_tp_trading_stop(price="0.12", qty="100")
    _assert_three_way(sess, paths, sid, short_q=_Q0, long_q=Decimal("100"))

    cr_line = next(l for l in preview["action_lines"] if l["hedge_action"] == "hedge_close_rest")
    cr_prep = prepare_line_order(
        line=cr_line,
        preview=preview,
        snap=_snap(long_qty=Decimal("100"), short_qty=_Q0, hedge_close_25_fill_confirmed=True),
        session_doc={"primary_side": "short", "hedge_close_25_fill_confirmed": True},
    )
    cr_link = cr_prep["order_link_id"]
    assert classify_event_ownership(order_link_id=cr_link, symbol="DOGEUSDT", active_setups={"DOGEUSDT": setup})[
        "action"
    ] == HEDGE_CLOSE_REST
    _fill_line_conditional(sess, cr_prep, hedge_action="hedge_close_rest", price="0.10", setup=setup)
    _assert_three_way(sess, paths, sid, short_q=_Q0, long_q=Decimal("0"))


def test_s4b_final_check_b_rehedge_qty_anticipates_outstanding_tp_only(s4b_env, monkeypatch):
    """pending_partial_tp = submitted/open TP qty, not confirmed fill; caps rehedge before TP fills."""
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    lc_active = {"tp_state": TP_ACTIVE, "tp_ack": True, "tp_submitted_qty": "100", "first_tp_done": True}
    doc = {"order_map": {"tp-ref": {"hedge_action": "hedge_close_25", "partial_tp_qty": "100"}}}
    plan_short = initial_rehedge_qty(
        symbol="DOGEUSDT",
        long_qty=Decimal("200"),
        short_qty=_Q0,
        lifecycle=lc_active,
        session_doc=doc,
        primary_side="short",
    )
    assert plan_short["ok"] and plan_short["qty"] == Decimal("100")
    assert plan_short["projected_long"] == Decimal("100")

    lc_no_tp = {"tp_state": "", "first_tp_done": False}
    blocked = initial_rehedge_qty(
        symbol="DOGEUSDT",
        long_qty=Decimal("200"),
        short_qty=_Q0,
        lifecycle=lc_no_tp,
        session_doc={},
        primary_side="short",
    )
    assert not blocked.get("ok")

    out = process_automatic_rehedge_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc={"primary_side": "short", "hedge_lifecycle_p1hfg": lc_no_tp},
        preview={
            "primary_side": "short",
            "action_lines": [
                {"hedge_action": "re_hedge_50", "live_line_ref": "rh1", "trigger_price_exchange": "0.5", "trigger_direction": "up"}
            ],
        },
        accounting=type("A", (), {"long_qty": Decimal("200"), "short_qty": _Q0})(),
        executor=None,
        submit_rehedge_fn=lambda _p: {"ok": True, "actual_exchange_writes": 0},
    )
    assert out.get("skipped") and out.get("reason") == "partial_tp_not_submitted_yet"

    satisfied = initial_rehedge_qty(
        symbol="DOGEUSDT",
        long_qty=Decimal("200"),
        short_qty=_Q0,
        lifecycle={"tp_state": "TP_FILLED", "first_tp_done": True},
        session_doc={},
        primary_side="short",
    )
    assert not satisfied.get("ok") and satisfied.get("error") == "rehedge_target_satisfied"

    restore = initial_rehedge_qty(
        symbol="DOGEUSDT",
        long_qty=Decimal("100"),
        short_qty=_Q0,
        lifecycle={"tp_state": "TP_FILLED", "first_tp_done": True},
        session_doc={},
        primary_side="short",
    )
    assert restore.get("ok") and restore.get("qty") == Decimal("100")