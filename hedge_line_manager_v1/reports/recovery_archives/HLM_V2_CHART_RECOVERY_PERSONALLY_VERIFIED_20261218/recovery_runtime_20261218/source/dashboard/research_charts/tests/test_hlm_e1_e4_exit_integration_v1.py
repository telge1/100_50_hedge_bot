"""HLM E1–E4 exit integration — local prepare-only tests (no exchange writes)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_exit_cancel_replace_v1 import CancelReplaceContext, CrPhase, run_cancel_replace_prepare
from research_charts.hlm_exit_execution_gate_v1 import HlmExitWriteForbidden, assert_exit_exchange_writes_forbidden
from research_charts.hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
from research_charts.hlm_exit_trading_stop_v1 import build_e1_full_long_tp_trading_stop, build_e2_full_short_sl_trading_stop
from research_charts.hlm_order_ownership_v1 import order_belongs_to_setup, setup_order_link_id
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, replay_ledger
from research_charts.hlm_simulation_accounting_v1 import fixture_doge_cycle_b


def _acct_ok() -> HlmAccountingState:
    fills = fixture_doge_cycle_b()[:3]
    return replay_ledger(fills, hedge_setup_id="hlm-sim-doge-cycle", symbol="DOGEUSDT")


@pytest.fixture(autouse=True)
def _forbid_live_writes(monkeypatch):
    monkeypatch.delenv("HLM_EXIT_LIVE_ARMED", raising=False)
    monkeypatch.delenv("HLM_WORKER_ALLOW_ORDER_WRITES", raising=False)


def test_e1_full_long_tp_parameter_matrix():
    p = build_e1_full_long_tp_trading_stop(
        symbol="DOGEUSDT", setup_id="setup-a", take_profit=Decimal("0.150000")
    )
    assert p["ok"] is True
    body = p["body"]
    assert body["category"] == "linear"
    assert body["symbol"] == "DOGEUSDT"
    assert body["positionIdx"] == 1
    assert body["tpslMode"] == "Full"
    assert body["tpOrderType"] == "Market"
    assert "takeProfit" in body
    assert p["do_not_set_stop_loss"] is True


def test_e2_full_short_sl_parameter_matrix():
    p = build_e2_full_short_sl_trading_stop(
        symbol="DOGEUSDT", setup_id="setup-a", short_qty=Decimal("500"), stop_loss=Decimal("0.140000")
    )
    assert p["ok"] is True
    body = p["body"]
    assert body["positionIdx"] == 2
    assert body["tpslMode"] == "Full"
    assert body["slOrderType"] == "Market"
    assert "stopLoss" in body


def test_e2_no_short_sl_when_short_zero():
    p = build_e2_full_short_sl_trading_stop(
        symbol="DOGEUSDT", setup_id="s", short_qty=Decimal("0"), stop_loss=Decimal("0.1")
    )
    assert p.get("skip") is True
    assert p["error"] == "short_size_zero"


def test_order_ownership_setup_scoped():
    oid = setup_order_link_id("setup-xyz", "long-tp")
    assert order_belongs_to_setup(oid, "setup-xyz")
    assert not order_belongs_to_setup(oid, "other-setup")
    assert not order_belongs_to_setup("foreign-order", "setup-xyz")


def test_rest_ack_without_ws_blocks_replace():
    ctx = CancelReplaceContext(
        leg="long_tp",
        symbol="DOGEUSDT",
        setup_id="s",
        target_price=Decimal("0.15"),
        long_qty=Decimal("1000"),
        short_qty=Decimal("0"),
        existing_order_id="old-id",
        order_link_id=setup_order_link_id("s", "long-tp"),
        order_status="New",
        ws_confirmed=False,
        cancel_ack_only=True,
    )
    out = run_cancel_replace_prepare(ctx)
    assert out["status"] == "BLOCKED"
    assert out.get("safety")


def test_cancel_then_replace_prepared():
    ctx = CancelReplaceContext(
        leg="long_tp",
        symbol="DOGEUSDT",
        setup_id="s",
        target_price=Decimal("0.15000"),
        long_qty=Decimal("1000"),
        short_qty=Decimal("500"),
        existing_order_id="oid-1",
        order_link_id=setup_order_link_id("s", "long-tp"),
        order_status="Untriggered",
        ws_confirmed=True,
    )
    out = run_cancel_replace_prepare(ctx)
    assert out["status"] == "PREPARED"
    assert out["replace_plan"]["body"]["positionIdx"] == 1
    assert CrPhase.PERSIST.value in out["context"]["steps"]


def test_cancel_fill_race_blocks():
    ctx = CancelReplaceContext(
        leg="short_sl",
        symbol="DOGEUSDT",
        setup_id="s",
        target_price=Decimal("0.14"),
        long_qty=Decimal("1000"),
        short_qty=Decimal("500"),
        existing_order_id="oid-2",
        order_link_id=setup_order_link_id("s", "short-sl"),
        order_status="Untriggered",
        ws_confirmed=True,
        fill_during_cancel=True,
    )
    out = run_cancel_replace_prepare(ctx)
    assert out["status"] == "BLOCKED"
    assert out.get("fill_race")


def test_partial_fill_ambiguous_status():
    ctx = CancelReplaceContext(
        leg="long_tp",
        symbol="DOGEUSDT",
        setup_id="s",
        target_price=Decimal("0.15"),
        long_qty=Decimal("1000"),
        short_qty=Decimal("0"),
        existing_order_id=None,
        order_link_id=setup_order_link_id("s", "long-tp"),
        order_status="UNKNOWN",
        ws_confirmed=False,
    )
    out = run_cancel_replace_prepare(ctx)
    assert out["status"] == "BLOCKED"


def test_foreign_order_protection():
    ctx = CancelReplaceContext(
        leg="long_tp",
        symbol="DOGEUSDT",
        setup_id="s",
        target_price=Decimal("0.15"),
        long_qty=Decimal("1000"),
        short_qty=Decimal("0"),
        existing_order_id="x",
        order_link_id="hlm-setup:other:long-tp",
        order_status="Untriggered",
        ws_confirmed=True,
    )
    out = run_cancel_replace_prepare(ctx)
    assert out["status"] == "BLOCKED"
    assert out["context"]["foreign_order"] is True


def test_tick_size_validation_invalid_trigger():
    p = build_e1_full_long_tp_trading_stop(
        symbol="DOGEUSDT", setup_id="s", take_profit=Decimal("0")
    )
    assert p["ok"] is False


def test_e4_dynamic_be_after_fills():
    acct = _acct_ok()
    plan = plan_dynamic_be_exit_sync(
        symbol="DOGEUSDT",
        setup_id=acct.hedge_setup_id,
        accounting=acct,
        position_snapshot=None,
        calculated_at="2026-01-01T00:00:00Z",
        exit_levels=None,
        existing_legs={},
    )
    if acct.long_qty > 0 and acct.short_qty > 0:
        assert plan.get("status") == "PREPARED"
        assert plan.get("tradeable_be_price")
        assert "legs" in plan


def test_emergency_100_100_blocks_be_orders():
    acct = HlmAccountingState(
        hedge_setup_id="s",
        symbol="DOGEUSDT",
        original_main_position_qty=Decimal("1000"),
        long_qty=Decimal("1000"),
        long_avg=Decimal("0.10"),
        short_qty=Decimal("1000"),
        short_avg=Decimal("0.10"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=2,
        ledger_revision="x",
        data_source="TEST",
        accounting_status="ok",
    )
    plan = plan_dynamic_be_exit_sync(
        symbol="DOGEUSDT",
        setup_id="s",
        accounting=acct,
        position_snapshot=None,
        calculated_at="2026-01-01T00:00:00Z",
        exit_levels=None,
        existing_legs={},
    )
    assert plan["status"] == "BLOCKED"
    assert plan["reason"] == "emergency_lock_100_100"


def test_missing_accounting_no_confirmed_be():
    plan = plan_dynamic_be_exit_sync(
        symbol="DOGEUSDT",
        setup_id="s",
        accounting=None,
        position_snapshot=None,
        calculated_at="2026-01-01T00:00:00Z",
        exit_levels={"long_tp_price": "0.1"},
        existing_legs={},
    )
    assert plan["status"] == "BLOCKED"


def test_absolute_execution_forbidden_armed_env(monkeypatch):
    monkeypatch.setenv("HLM_EXIT_LIVE_ARMED", "1")
    with pytest.raises(HlmExitWriteForbidden):
        assert_exit_exchange_writes_forbidden()


def test_all_plans_marked_prepare_only():
    p = build_e1_full_long_tp_trading_stop(
        symbol="DOGEUSDT", setup_id="s", take_profit=Decimal("0.15000")
    )
    assert p["prepare_only"] is True
    assert p["exchange_verification"] == "EXCHANGE_VERIFICATION_PENDING"