"""S3A — SHORT primary WS ownership, merge, ledger (mock-only)."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

import pytest

from research_charts.hlm_direction_config_v1 import SHORT_PRIMARY_NOT_IMPLEMENTED
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED, net_initial_hedge_open_qty
from research_charts.hlm_hedge_schema_v1 import DIRECTION_UP as UP
from research_charts.hlm_hedge_targets_v1 import initial_hedge_qty
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_conditional_prepare_v1 import prepare_buy_stop_market_conditional, prepare_main_short_open
from research_charts.hlm_live_mock_session_v1 import open_mock_session
from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id
from research_charts.hlm_live_real_store_v1 import load_real_session
from research_charts.hlm_live_service_v1 import live_start
from research_charts.hlm_position_authority_contract_v1 import resolve_primary_position_for_hedge_tick
from research_charts.hlm_setup_actions_v1 import MAIN_LONG_OPEN, MAIN_SHORT_OPEN
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_HEDGE_OPEN_50, evaluate_trade_coordinator
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership, resolve_action_for_link
from research_charts.tests.test_hlm_short_primary_s3_entry_initial_hedge_mock_v1 import _prep_short, s3_env

_REPO = Path(__file__).resolve().parents[4]
_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


def _session_accounting(paths, sid: str) -> dict[str, str]:
    doc = load_real_session("DOGEUSDT", sid, root=paths["real_exec"]) or {}
    acct = doc.get("accounting") or {}
    return {
        "long_qty": str(acct.get("long_qty") or "0"),
        "short_qty": str(acct.get("short_qty") or "0"),
    }


def test_scenario_a_full_short_entry_hedge_lifecycle_400_200(s3_env):
    ws, paths = s3_env
    prep = _prep_short(ws, planned_long_qty="400")
    preview = prep["preview"]
    sid = preview["live_setup_id"]
    setup = sid.replace("-live", "")
    sess = open_mock_session("DOGEUSDT", sid)
    sess.preview.update(preview)

    st = sess.start_mock(body={"readiness_variant": "B", "primary_side": "short"})
    assert st.get("actual_exchange_writes") == 0
    eng = sess.engine.ensure_setup("DOGEUSDT", setup)
    assert eng.accounting is None or eng.accounting.short_qty == 0

    entry_oid = st["placed_orders"][0]["order_id"]
    link = sess.book.orders[entry_oid]["ws_order_link_id"]
    owner_pre = classify_event_ownership(
        order_link_id=str(link), symbol="DOGEUSDT", active_setups={"DOGEUSDT": setup}
    )
    assert owner_pre["ownership"] == "accepted"
    assert owner_pre["action"] == MAIN_SHORT_OPEN

    fr = sess.fill_order(entry_oid, price="0.10")
    assert any(
        r.get("ownership", {}).get("ownership") == "accepted"
        and r.get("ownership", {}).get("action") == MAIN_SHORT_OPEN
        and r.get("applied") in ("applied", True)
        for r in (fr.get("worker_results") or [])
    )
    acct = eng.accounting
    assert acct is not None
    assert acct.short_qty == Decimal("400")
    assert sess.book.short_qty == Decimal("400")
    assert Decimal(fr["accounting"]["short_qty"]) == Decimal("400")

    pa = resolve_primary_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={
            "live_setup_id": sid,
            "primary_side": "short",
            "entry_submit_status": "ORDER_CONFIRMED",
            "real_session_active": True,
        },
        preview=preview,
        accounting_long=acct.long_qty,
        accounting_short=acct.short_qty,
        fresh_positions_fn=None,
        executor=None,
    )
    assert pa.get("state") == "CONFIRMED_SHORT_ACTIVE"
    assert pa.get("authorized_for_hedge_execution") is True

    plan = net_initial_hedge_open_qty(
        long_qty=acct.long_qty,
        short_qty=acct.short_qty,
        snap=None,
        order_map={},
        step=Decimal("1"),
        primary_side="short",
    )
    assert plan.get("ok") and plan["qty"] == Decimal("200")

    coord = evaluate_trade_coordinator(
        session_doc={
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "primary_side": "short",
            "real_session_active": True,
            "entry_submit_status": "ORDER_CONFIRMED",
            "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED},
            "accounting": {"long_qty": "0", "short_qty": "400"},
        },
        symbol="DOGEUSDT",
        live_setup_id=sid,
        accounting_long=Decimal("0"),
        accounting_short=Decimal("400"),
        open_orders=[],
        preview=preview,
    )
    assert coord.get("main_state") == "S3_SHORT_CONFIRMED"
    assert coord.get("primary_next_action") == ACTION_HEDGE_OPEN_50

    hp = prepare_buy_stop_market_conditional(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        live_line_ref="test-hedge-open",
        revision=int(preview.get("revision") or 1),
        hedge_action="hedge_open_50",
        trigger_price=Decimal("0.15"),
        trigger_direction=UP,
        qty=initial_hedge_qty(Decimal("400")),
    )
    ho = sess.book.place_prepared(hp, hedge_action="hedge_open_50")
    sess.fill_order(ho["order_id"], price="0.11")

    assert sess.book.short_qty == Decimal("400")
    assert sess.book.long_qty == Decimal("200")
    assert eng.accounting.short_qty == Decimal("400")
    assert eng.accounting.long_qty == Decimal("200")

    recon_before_sync = {
        "book_s": sess.book.short_qty,
        "book_l": sess.book.long_qty,
        "ledger_s": eng.accounting.short_qty,
        "ledger_l": eng.accounting.long_qty,
    }
    assert recon_before_sync["book_s"] == recon_before_sync["ledger_s"] == Decimal("400")
    assert recon_before_sync["book_l"] == recon_before_sync["ledger_l"] == Decimal("200")

    recon = sess.mock_reconcile()
    assert recon.get("ok") is True
    assert recon.get("mismatches") == []

    sess_acct = _session_accounting(paths, sid)
    assert Decimal(sess_acct["short_qty"]) == Decimal("400")
    assert Decimal(sess_acct["long_qty"]) == Decimal("200")


def test_scenario_b_entry_order_link_identity(s3_env):
    prep = _prep_short(s3_env[0])
    sid = prep["preview"]["live_setup_id"]
    setup = sid.replace("-live", "")
    short_link = hedge_line_order_link_id(sid, "live-entry", hedge_action="main_short_open")
    long_link = hedge_line_order_link_id(sid, "live-entry", hedge_action="main_long_open")
    assert resolve_action_for_link(short_link, setup) == MAIN_SHORT_OPEN
    assert resolve_action_for_link(long_link, setup) == MAIN_LONG_OPEN
    bad = classify_event_ownership(
        order_link_id="h:deadbeef:deadbeef",
        symbol="DOGEUSDT",
        active_setups={"DOGEUSDT": setup},
    )
    assert bad.get("ownership") == "quarantine"


def test_scenario_c_duplicate_short_fill_deduped(s3_env):
    prep = _prep_short(s3_env[0], planned_long_qty="400")
    sid = prep["preview"]["live_setup_id"]
    setup = sid.replace("-live", "")
    sess = open_mock_session("DOGEUSDT", sid)
    sess.preview.update(prep["preview"])
    sess.start_mock(body={"readiness_variant": "B", "primary_side": "short"})
    prep_row = prepare_main_short_open(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        live_line_ref="live-entry",
        revision=1,
        entry_type="Market",
        qty=Decimal("400"),
        limit_price=None,
    )
    row = sess.book.place_prepared(prep_row, hedge_action="main_short_open")
    fast, full = sess.book.fill(row["order_id"], price=Decimal("0.10"))
    sess.engine.ingest_ws_message(fast)
    sess.engine.ingest_ws_message(full)
    sess.engine.ingest_ws_message(fast)
    sess.engine.ingest_ws_message(full)
    acct = sess.engine.ensure_setup("DOGEUSDT", setup).accounting
    assert acct.short_qty == Decimal("400")


def test_short_real_start_still_blocked(s3_env, monkeypatch):
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    prep = _prep_short(s3_env[0], force_refresh=True)
    sid = prep["preview"]["live_setup_id"]
    blocked = live_start(
        {
            "symbol": "DOGEUSDT",
            "hedge_setup_id": sid,
            "user_confirmed_real_start": True,
            "primary_side": "short",
        }
    )
    assert blocked.get("reason") == SHORT_PRIMARY_NOT_IMPLEMENTED
    assert int(blocked.get("actual_exchange_writes") or 0) == 0