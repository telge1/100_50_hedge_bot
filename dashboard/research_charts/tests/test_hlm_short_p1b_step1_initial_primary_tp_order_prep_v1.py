"""SHORT P1B Step 1 — shared initial primary TP order preparation (prepare-only)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE
from research_charts.hlm_exit_cancel_replace_v1 import CancelReplaceContext, run_cancel_replace_prepare
from research_charts.hlm_exit_sync_v1 import plan_initial_long_tp_exit_sync, plan_initial_primary_tp_exit_sync
from research_charts.hlm_exit_trading_stop_v1 import (
    build_e1_full_long_tp_trading_stop,
    build_full_primary_tp_trading_stop,
)
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState

_SYM = "DOGEUSDT"
_SETUP = "hlm-short-p1b-step1"
_TP = Decimal("0.04400")


@pytest.fixture(autouse=True)
def _instrument_meta(monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )


@pytest.fixture(autouse=True)
def _forbid_live_writes(monkeypatch):
    monkeypatch.delenv("HLM_EXIT_LIVE_ARMED", raising=False)
    monkeypatch.delenv("HLM_WORKER_ALLOW_ORDER_WRITES", raising=False)


def _long_only_ledger() -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("500"),
        long_avg=Decimal("0.04200"),
        short_qty=Decimal("0"),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=1,
        ledger_revision="rev-long",
        data_source="TEST",
        accounting_status="ok",
    )


def _short_only_ledger() -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("0"),
        long_avg=None,
        short_qty=Decimal("500"),
        short_avg=Decimal("0.04600"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=1,
        ledger_revision="rev-short",
        data_source="TEST",
        accounting_status="ok",
    )


def test_short_initial_tp_prepared_full_tp_market_no_stop_loss():
    sync = plan_initial_primary_tp_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=_short_only_ledger(),
        exit_levels={"short_tp_price": str(_TP)},
        existing_legs=None,
        profile=SHORT_PRIMARY_PROFILE,
    )
    assert sync["status"] == "PREPARED"
    assert sync["exit_phase"] == "initial"
    assert sync["order_execution_disabled"] is True
    assert sync["exchange_verification"] == "EXCHANGE_VERIFICATION_PENDING"
    leg = sync["legs"]["short_tp"]
    assert leg["ok"] is True
    assert leg["leg"] == "short_tp"
    assert leg["prepare_only"] is True
    body = leg["body"]
    assert body["positionIdx"] == 2
    assert body["tpslMode"] == "Full"
    assert body["tpOrderType"] == "Market"
    assert "takeProfit" in body
    assert "stopLoss" not in body
    assert leg["order_link_id"] == setup_order_link_id(_SETUP, "short-tp")


def test_short_blocks_when_long_hedge_open():
    acct = _short_only_ledger()
    acct = HlmAccountingState(
        hedge_setup_id=acct.hedge_setup_id,
        symbol=acct.symbol,
        original_main_position_qty=acct.original_main_position_qty,
        long_qty=Decimal("100"),
        long_avg=Decimal("0.045"),
        short_qty=acct.short_qty,
        short_avg=acct.short_avg,
        realized_gross_pnl=acct.realized_gross_pnl,
        fees_paid=acct.fees_paid,
        funding_net=acct.funding_net,
        fill_count=acct.fill_count,
        ledger_revision=acct.ledger_revision,
        data_source=acct.data_source,
        accounting_status=acct.accounting_status,
    )
    sync = plan_initial_primary_tp_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=acct,
        exit_levels={"short_tp_price": str(_TP)},
        existing_legs=None,
        profile=SHORT_PRIMARY_PROFILE,
    )
    assert sync["status"] == "BLOCKED"
    assert sync["reason"] == "hedge_already_filled"


def test_short_uses_exit_level_short_tp_price_not_strategy_key():
    sync = plan_initial_primary_tp_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=_short_only_ledger(),
        exit_levels={"initial_short_tp_price": "0.099", "short_tp_price": str(_TP)},
        existing_legs=None,
        profile=SHORT_PRIMARY_PROFILE,
    )
    assert sync["status"] == "PREPARED"
    assert sync["short_tp_price"] == format(_TP, "f")


def test_short_tp_cancel_replace_uses_tp_builder_not_sl():
    ctx = CancelReplaceContext(
        leg="short_tp",
        symbol=_SYM,
        setup_id=_SETUP,
        target_price=_TP,
        long_qty=Decimal("0"),
        short_qty=Decimal("500"),
        existing_order_id="oid-stp",
        order_link_id=setup_order_link_id(_SETUP, "short-tp"),
        order_status="Untriggered",
        ws_confirmed=True,
    )
    out = run_cancel_replace_prepare(ctx)
    assert out["status"] == "PREPARED"
    replace = out["replace_plan"]
    assert replace["leg"] == "short_tp"
    assert "takeProfit" in replace["body"]
    assert "stopLoss" not in replace["body"]
    assert replace["body"]["positionIdx"] == 2


def test_long_wrapper_parity_with_shared_builder():
    direct = build_e1_full_long_tp_trading_stop(symbol=_SYM, setup_id=_SETUP, take_profit=_TP)
    shared = build_full_primary_tp_trading_stop(
        symbol=_SYM, setup_id=_SETUP, take_profit=_TP, profile=LONG_PRIMARY_PROFILE
    )
    assert direct == shared


def test_long_initial_sync_unchanged_contract():
    sync = plan_initial_long_tp_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=_long_only_ledger(),
        exit_levels={"long_tp_price": "0.05000"},
        existing_legs=None,
    )
    assert sync["status"] == "PREPARED"
    assert sync["long_tp_price"] == "0.05000"
    assert sync["short_sl_price"] is None
    assert set(sync["legs"]) == {"long_tp"}
    assert sync["legs"]["long_tp"]["body"]["positionIdx"] == 1


def test_long_accounting_none_blocked_matches_baseline():
    sync = plan_initial_long_tp_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=None,
        exit_levels={"long_tp_price": "0.05000"},
        existing_legs=None,
    )
    assert sync["status"] == "BLOCKED"
    assert sync["reason"] == "no_long_position"
    assert sync["symbol"] == _SYM
    assert sync["setup_id"] == _SETUP
    assert sync["order_execution_disabled"] is True
    assert sync["exchange_verification"] == "EXCHANGE_VERIFICATION_PENDING"
    assert "legs" not in sync


def test_short_accounting_none_blocked_no_exception():
    sync = plan_initial_primary_tp_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=None,
        exit_levels={"short_tp_price": str(_TP)},
        existing_legs=None,
        profile=SHORT_PRIMARY_PROFILE,
    )
    assert sync["status"] == "BLOCKED"
    assert sync["reason"] == "no_short_position"
    assert "legs" not in sync


def test_short_missing_exit_level_price_blocked():
    sync = plan_initial_primary_tp_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=_short_only_ledger(),
        exit_levels={"initial_short_tp_price": str(_TP)},
        existing_legs=None,
        profile=SHORT_PRIMARY_PROFILE,
    )
    assert sync["status"] == "BLOCKED"
    assert sync["reason"] == "missing_initial_short_tp_price"