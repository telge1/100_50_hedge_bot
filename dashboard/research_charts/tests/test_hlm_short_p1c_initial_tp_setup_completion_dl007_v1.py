"""SHORT P1C — initial SHORT TP fill → setup completion → DL007 long hedge remainder."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_exit_phase_v1 import persist_initial_short_tp
from research_charts.hlm_exit_remainder_apply_v1 import reconcile_initial_long_tp_setup_completion
from research_charts.hlm_exit_state_v1 import delete_exit_state, load_exit_state
from research_charts.hlm_live_mock_exchange_adapter_v1 import MockExchangeBook
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import init_env
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_DL007_SHORT_REMAINDER,
    ACTION_INITIAL_LONG_TP_SETUP_COMPLETION,
    evaluate_trade_coordinator,
)


def test_short_primary_dl007_closes_long_hedge_remainder_only():
    book = MockExchangeBook(symbol="DOGEUSDT", base_setup_id="hlm-dogeusdt-test")
    book.long_qty = Decimal("250")
    book.long_avg = Decimal("0.09")
    book.short_qty = Decimal("0")
    acct = HlmAccountingState(
        hedge_setup_id="hlm-dogeusdt-test",
        symbol="DOGEUSDT",
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("250"),
        long_avg=Decimal("0.09"),
        short_qty=Decimal("0"),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=2,
        ledger_revision="t",
        data_source="test",
        accounting_status="ok",
    )
    delete_exit_state("hlm-dogeusdt-test", symbol="DOGEUSDT")
    persist_initial_short_tp(hedge_setup_id="hlm-dogeusdt-test", symbol="DOGEUSDT", price=Decimal("0.07"))
    session_doc = {
        "primary_side": "short",
        "live_setup_id": "hlm-dogeusdt-test-live",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
    }
    out = reconcile_initial_long_tp_setup_completion(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-test",
        accounting=acct,
        book=book,
        ws_confirmed_final=True,
        session_doc=session_doc,
    )
    assert out.get("setup_completed") is True
    assert out["dl007"]["status"] == "ARMED"
    assert book.long_qty == Decimal("0")
    assert book.short_qty == Decimal("0")
    assert load_exit_state("hlm-dogeusdt-test", symbol="DOGEUSDT").setup_completed is True


def test_coordinator_allows_setup_completion_and_dl007_short_primary(init_env):
    from research_charts.tests.test_hlm_short_p1b_step2_initial_primary_tp_coordinator_v1 import (
        _preview_short,
        _session_short,
    )
    from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import _ledger

    persist_initial_short_tp(hedge_setup_id="hlm-dogeusdt-test", symbol="DOGEUSDT", price=Decimal("0.07"))
    ledger = _ledger(short="0", long="250")
    preview = _preview_short()
    preview["hedge_setup_id"] = "hlm-dogeusdt-test"
    preview["live_setup_id"] = "hlm-dogeusdt-test-live"
    sess = _session_short(ledger, real_session_active=True, hlm_main_state="S8_HEDGE_CYCLE_ACTIVE")
    sess["live_setup_id"] = "hlm-dogeusdt-test-live"
    coord = evaluate_trade_coordinator(
        session_doc=sess,
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-test-live",
        accounting_long=Decimal("250"),
        accounting_short=Decimal("0"),
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    assert ACTION_INITIAL_LONG_TP_SETUP_COMPLETION in allowed
    assert ACTION_DL007_SHORT_REMAINDER in allowed


_BASE = "hlm-dogeusdt-test"
_LIVE = f"{_BASE}-live"


def test_short_primary_cancels_unfilled_opening_hedge_real_executor_path(init_env, monkeypatch, tmp_path):
    """Scenario B — REAL remainder/cleanup chain; mock exchange transport only (no book, no long-exit seed)."""
    from research_charts.hlm_order_ownership_v1 import compact_order_link_id
    from research_charts.hlm_position_authority_v1 import ingest_rest_reconcile
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
    from research_charts.hlm_trade_coordinator_v1 import (
        ACTION_INITIAL_LONG_TP_SETUP_COMPLETION,
        require_coordinator_write_authorization,
    )
    from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import with_positions_read_for_tests
    from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import _ledger
    from research_charts.tests.test_hlm_short_p1b_step2_initial_primary_tp_coordinator_v1 import (
        _preview_short,
        _session_short,
    )

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")

    gen = 5
    link = compact_order_link_id(_BASE, "hedge-open-50", generation=gen)
    oid = "scenario-b-opening-hedge"
    open_orders = [
        {
            "orderId": oid,
            "orderLinkId": link,
            "orderStatus": "New",
            "side": "Sell",
            "reduceOnly": False,
        }
    ]
    ex = MagicMock()
    ex.fetch_open_orders.return_value = open_orders
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }

    delete_exit_state(_BASE, symbol="DOGEUSDT")
    persist_initial_short_tp(hedge_setup_id=_BASE, symbol="DOGEUSDT", price=Decimal("0.07"))
    ledger = _ledger(short="0", long="0")
    preview = _preview_short()
    preview["hedge_setup_id"] = _BASE
    preview["live_setup_id"] = _LIVE
    reconcile = with_positions_read_for_tests(
        {"ok": True, "positions": {"ok": True, "long": [], "short": []}}
    )
    position_authority = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=_LIVE,
        trade_generation=gen,
        reconcile=reconcile,
    )
    session_doc = _session_short(
        ledger,
        real_session_active=True,
        entry_submit_status="ORDER_CONFIRMED",
    )
    session_doc["live_setup_id"] = _LIVE
    session_doc["trade_generation"] = gen
    session_doc["position_authority"] = position_authority
    session_doc["exit_legs"] = {
        "short_tp": {
            "confirmed_price": "0.07",
            "exchange_confirmed_price": "0.07",
            "confirmation_status": "exchange_confirmed",
            "exit_phase_owner": "initial",
        }
    }
    session_doc["confirmed_position_snapshot"] = {"long_qty": "0", "short_qty": "0"}

    coord = evaluate_trade_coordinator(
        session_doc=session_doc,
        symbol="DOGEUSDT",
        live_setup_id=_LIVE,
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        open_orders=open_orders,
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    assert ACTION_INITIAL_LONG_TP_SETUP_COMPLETION in allowed
    gate = require_coordinator_write_authorization(
        session_doc=session_doc,
        symbol="DOGEUSDT",
        live_setup_id=_LIVE,
        action=ACTION_INITIAL_LONG_TP_SETUP_COMPLETION,
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        open_orders=open_orders,
        open_orders_snapshot_ok=True,
        preview=preview,
        source_path="test_short_p1c_scenario_b",
        stage_pending=False,
    )
    assert gate.get("authorized"), gate

    acct = HlmAccountingState(
        hedge_setup_id=_BASE,
        symbol="DOGEUSDT",
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("0"),
        long_avg=None,
        short_qty=Decimal("0"),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=2,
        ledger_revision="t",
        data_source="test",
        accounting_status="ok",
    )
    out = reconcile_initial_long_tp_setup_completion(
        symbol="DOGEUSDT",
        setup_id=_BASE,
        accounting=acct,
        executor=ex,
        ws_confirmed_final=True,
        session_doc=session_doc,
    )
    assert out.get("setup_completed") is True, out
    cleanup = out.get("opening_hedge_cleanup") or {}
    assert cleanup.get("skipped") is False, cleanup
    assert (cleanup.get("hedge_cancel_authorization") or {}).get("allowed") is True
    assert int(out.get("actual_exchange_writes") or 0) >= 1
    ex.fetch_open_orders.assert_called()
    ex.cancel_setup_order.assert_called_once()
    assert ex.cancel_setup_order.call_args.kwargs.get("order_id") == oid


def test_short_primary_terminal_cleanup_via_long_exit_tick_after_hedge_filled(monkeypatch, tmp_path):
    """Scenario A — DL007 flat; production cleanup tick with coordinator enforcement."""
    from research_charts.hlm_central_state_snapshot_v1 import S9_EXIT_RECONCILIATION
    from research_charts.hlm_hedge_open_cancel_v1 import process_long_exit_order_cleanup_tick
    from research_charts.hlm_order_ownership_v1 import compact_order_link_id
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
    from research_charts.hlm_trade_coordinator_v1 import (
        ACTION_TRADE_EXIT_ORDER_CLEANUP,
        require_coordinator_write_authorization,
    )
    from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import (
        build_open_hedge_cancel_authorization,
        seed_full_long_exit_evidence,
    )
    from research_charts.tests.test_hlm_long_exit_order_cleanup_v1 import _SETUP as _AUTH_SETUP, _SID as _AUTH_SID
    from research_charts.tests.test_hlm_p1hfh_hedge_execution_safety_v1 import _preview
    from research_charts.tests.test_hlm_short_p1b_step2_initial_primary_tp_coordinator_v1 import _preview_short

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    setup = _AUTH_SETUP
    sid = _AUTH_SID
    orphan_id = "92b8bc7f"
    link = compact_order_link_id(setup, "re-hedge-50", generation=3)
    open_orders = [
        {
            "orderId": orphan_id,
            "orderLinkId": link,
            "orderStatus": "Untriggered",
            "side": "Sell",
            "reduceOnly": False,
        }
    ]
    preview_coord = _preview_short()
    preview_coord["hedge_setup_id"] = setup
    preview_auth = _preview()
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": 3,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {},
        "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": "REHEDGE_ACTIVE"},
    }
    seed_full_long_exit_evidence(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=3,
        long_qty_before="400",
    )
    ex = MagicMock()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    rec = {"ok": True, "positions": {"ok": True, "long": [], "short": []}}
    build_open_hedge_cancel_authorization(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=sid,
        session_doc=session,
        preview=preview_auth,
        open_orders=open_orders,
        reconcile=rec,
        executor=ex,
    )
    session_short = {**session, "primary_side": "short", "hlm_main_state": S9_EXIT_RECONCILIATION}
    coord = evaluate_trade_coordinator(
        session_doc=session_short,
        symbol="DOGEUSDT",
        live_setup_id=sid,
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        open_orders=open_orders,
        open_orders_snapshot_ok=True,
        preview=preview_coord,
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    assert ACTION_TRADE_EXIT_ORDER_CLEANUP in allowed
    gate = require_coordinator_write_authorization(
        session_doc=session_short,
        symbol="DOGEUSDT",
        live_setup_id=sid,
        action=ACTION_TRADE_EXIT_ORDER_CLEANUP,
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        open_orders=open_orders,
        open_orders_snapshot_ok=True,
        preview=preview_coord,
        source_path="test_short_p1c_terminal_cleanup",
        stage_pending=False,
    )
    assert gate.get("authorized"), gate
    out = process_long_exit_order_cleanup_tick(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        setup_id=setup,
        session_doc=session,
        preview=preview_auth,
        executor=ex,
        open_orders=open_orders,
        open_orders_snapshot_ok=True,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        position_authority=session.get("position_authority"),
        allow_exchange_writes=True,
    )
    assert out.get("full_exit_confirmed")
    assert out.get("skipped") is False, out
    assert int((out.get("opening_cancel_plan") or {}).get("pending_count") or 0) >= 1
    assert int(out.get("actual_exchange_writes") or 0) >= 1
    ex.cancel_setup_order.assert_called_once()
    assert ex.cancel_setup_order.call_args.kwargs.get("order_id") == orphan_id