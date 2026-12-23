"""SHORT P1C — initial SHORT TP fill → setup completion → DL007 long hedge remainder."""

from __future__ import annotations

from decimal import Decimal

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