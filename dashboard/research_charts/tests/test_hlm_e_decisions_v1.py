"""Approved exit decisions DL-006 / DL-007 / DL-008 (prepare-only)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_exit_cancel_replace_v1 import CancelReplaceContext, run_cancel_replace_prepare
from research_charts.hlm_exit_decisions_v1 import (
    be_between_ticks,
    dl007_be_tick_exit_prices,
    plan_dl006_profitable_full_close,
    plan_dl007_remainder_close,
    plan_dl008_cancel_replace_recovery,
)
from research_charts.hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
from research_charts.hlm_instrument_precision_v1 import prime_instrument_cache
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_FINAL_CLOSE
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, replay_ledger
from research_charts.hlm_simulation_accounting_v1 import fixture_doge_cycle_b

DOGE_META = {
    "symbol": "DOGEUSDT",
    "price_scale": 5,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "source": "test",
}


@pytest.fixture(autouse=True)
def _doge_tick():
    prime_instrument_cache("DOGEUSDT", DOGE_META)
    yield


_SETUP = "hlm-sim-doge-cycle"


def _acct_dict(**kw) -> HlmAccountingState:
    base = replay_ledger(fixture_doge_cycle_b()[:4], hedge_setup_id=_SETUP, symbol="DOGEUSDT")
    for k, v in kw.items():
        setattr(base, k, v)
    return base


def _status_stub(acct: HlmAccountingState) -> dict:
    return {
        "symbol": "DOGEUSDT",
        "hedge_setup_id": _SETUP,
        "accounting": acct.to_dict(),
        "exit_levels": {},
    }


def test_dl006_breached_positive_net():
    acct = _acct_dict(accounting_status="ok")
    mark = Decimal("0.20000")
    be = Decimal("0.15000")
    p = plan_dl006_profitable_full_close(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        accounting=acct,
        combined_be_price=be,
        mark_price=mark,
    )
    assert p["status"] == "ARMED"
    assert p["action"] == "full_market_close_both"
    assert len(p["close_plans"]) >= 1


def test_dl006_breached_negative_net():
    acct = _acct_dict(
        accounting_status="ok",
        realized_gross_pnl=Decimal("-500"),
        fees_paid=Decimal("10"),
    )
    mark = Decimal("0.15001")
    be = Decimal("0.15000")
    p = plan_dl006_profitable_full_close(
        symbol="DOGEUSDT", setup_id=_SETUP, accounting=acct, combined_be_price=be, mark_price=mark
    )
    assert p["status"] == "NOT_ARMED"
    assert p["reason"] == "expected_net_negative_after_fees"


def test_dl006_missing_accounting():
    acct = _acct_dict(accounting_status="stale")
    p = plan_dl006_profitable_full_close(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        accounting=acct,
        combined_be_price=Decimal("0.1"),
        mark_price=Decimal("0.2"),
    )
    assert p["status"] == "BLOCKED"


def test_dl007_shared_center_exit_prices():
    acct = _acct_dict()
    stub = _status_stub(acct)
    r = dl007_be_tick_exit_prices("DOGEUSDT", Decimal("0.150005"), stub)
    assert r["ok"] is True
    center = Decimal(r["center_be_tradeable"])
    assert Decimal(r["long_tp_price"]) == center
    assert Decimal(r["short_sl_price"]) == center


def test_dl007_tick_prices_bnb_precision():
    prime_instrument_cache(
        "BNBUSDT",
        {"symbol": "BNBUSDT", "tick_size": "0.10", "price_scale": 2, "qty_step": "0.01", "min_order_qty": "0.01"},
    )
    acct = replay_ledger([], hedge_setup_id="s", symbol="BNBUSDT")
    acct.long_qty = Decimal("1")
    acct.long_avg = Decimal("600")
    acct.short_qty = Decimal("0.5")
    acct.short_avg = Decimal("600")
    acct.accounting_status = "ok"
    stub = {"symbol": "BNBUSDT", "accounting": acct.to_dict(), "exit_levels": {}}
    r = dl007_be_tick_exit_prices("BNBUSDT", Decimal("601.05"), stub)
    assert r["ok"] is True
    assert Decimal(r["long_tp_price"]) == Decimal(r["short_sl_price"])
    assert Decimal(r["long_tp_price"]) == Decimal(r["center_be_tradeable"])


def test_be_between_ticks():
    b = be_between_ticks("DOGEUSDT", Decimal("0.150005"))
    assert b["ok"] is True
    assert b["between_ticks"] is True


def test_dl007_short_sl_first_final_remainder_long():
    p = plan_dl007_remainder_close(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        closed_leg="short_sl",
        remaining_leg="long",
        remaining_qty=Decimal("1000"),
        last_fill_action=HEDGE_FINAL_CLOSE,
        ws_confirmed_final=True,
    )
    assert p["status"] == "ARMED"
    assert p["close_plan"]["reduceOnly"] is True


def test_dl007_long_tp_first_final():
    p = plan_dl007_remainder_close(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        closed_leg="long_tp",
        remaining_leg="short",
        remaining_qty=Decimal("500"),
        last_fill_action=HEDGE_FINAL_CLOSE,
        ws_confirmed_final=True,
    )
    assert p["status"] == "ARMED"


def test_dl007_no_remainder_on_partial_hedge():
    p = plan_dl007_remainder_close(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        closed_leg="short_sl",
        remaining_leg="long",
        remaining_qty=Decimal("1000"),
        last_fill_action=HEDGE_CLOSE_25,
        ws_confirmed_final=True,
    )
    assert p["reason"] == "partial_hedge_close_not_final"


def test_dl007_no_double_close():
    p = plan_dl007_remainder_close(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        closed_leg="long_tp",
        remaining_leg="short",
        remaining_qty=Decimal("100"),
        last_fill_action=HEDGE_FINAL_CLOSE,
        ws_confirmed_final=True,
        prior_close_order_id="already-sent",
    )
    assert p["status"] == "BLOCKED"


def test_dl008_cancel_ok_replace_rejected_restore():
    r = plan_dl008_cancel_replace_recovery(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        leg="long_tp",
        prior_protection={"confirmed_price": "0.15000"},
        cancel_succeeded=True,
        replace_rejected=True,
        replace_ok=False,
        exchange_status_unknown=False,
        long_qty=Decimal("1000"),
        short_qty=Decimal("500"),
    )
    assert r["status"] == "RESTORE_PREPARED"
    assert r["auto_emergency_execute"] is False


def test_dl008_unknown_exchange_critical():
    r = plan_dl008_cancel_replace_recovery(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        leg="short_sl",
        prior_protection=None,
        cancel_succeeded=None,
        replace_rejected=False,
        replace_ok=False,
        exchange_status_unknown=True,
        long_qty=Decimal("1"),
        short_qty=Decimal("1"),
    )
    assert r["status"] == "CRITICAL_SAFETY"
    assert r["auto_emergency_execute"] is False


def test_dl008_critical_no_auto_emergency_when_restore_fails():
    r = plan_dl008_cancel_replace_recovery(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        leg="long_tp",
        prior_protection=None,
        cancel_succeeded=True,
        replace_rejected=True,
        replace_ok=False,
        exchange_status_unknown=False,
        long_qty=Decimal("1"),
        short_qty=Decimal("0"),
    )
    assert r["status"] == "CRITICAL_SAFETY"
    assert "no_automatic_emergency_orders" in r["steps"]


def test_sync_includes_dl007_prices():
    acct = _acct_dict()
    plan = plan_dynamic_be_exit_sync(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        accounting=acct,
        position_snapshot=None,
        calculated_at="2026-01-01T00:00:00Z",
        exit_levels=None,
        existing_legs={},
    )
    assert plan.get("status") == "PREPARED"
    assert plan["approved_decisions"]["DL-007"]["ok"] is True
    be_px = Decimal(plan["tradeable_be_price"])
    assert Decimal(plan["long_tp_price"]) == be_px
    assert Decimal(plan["short_sl_price"]) == be_px


def test_dl007_ws_not_confirmed_no_remainder():
    p = plan_dl007_remainder_close(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        closed_leg="long_tp",
        remaining_leg="short",
        remaining_qty=Decimal("100"),
        last_fill_action=HEDGE_FINAL_CLOSE,
        ws_confirmed_final=False,
    )
    assert p["reason"] == "final_exit_not_ws_confirmed"


def test_dl007_simultaneous_sides_still_one_remainder_plan():
    """Near-simultaneous final exits: only the side that still has qty gets one remainder prepare."""
    long_done = plan_dl007_remainder_close(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        closed_leg="long_tp",
        remaining_leg="short",
        remaining_qty=Decimal("0"),
        last_fill_action=HEDGE_FINAL_CLOSE,
        ws_confirmed_final=True,
    )
    assert long_done["reason"] == "no_remaining_position"
    short_done = plan_dl007_remainder_close(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        closed_leg="short_sl",
        remaining_leg="long",
        remaining_qty=Decimal("500"),
        last_fill_action=HEDGE_FINAL_CLOSE,
        ws_confirmed_final=True,
    )
    assert short_done["status"] == "ARMED"


def test_dl007_partial_final_exit_small_remainder():
    p = plan_dl007_remainder_close(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        closed_leg="short_sl",
        remaining_leg="long",
        remaining_qty=Decimal("0.0001"),
        last_fill_action=HEDGE_FINAL_CLOSE,
        ws_confirmed_final=True,
    )
    assert p["status"] == "ARMED"
    assert Decimal(p["close_plan"]["qty"]) == Decimal("0.0001")


def test_cr_attach_dl008_on_invalid_replace_price(monkeypatch):
    ctx = CancelReplaceContext(
        leg="long_tp",
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        target_price=Decimal("0"),
        long_qty=Decimal("100"),
        short_qty=Decimal("0"),
        existing_order_id="o1",
        order_link_id=setup_order_link_id(_SETUP, "long-tp"),
        order_status="Untriggered",
        ws_confirmed=True,
    )
    out = run_cancel_replace_prepare(ctx)
    assert out["status"] == "BLOCKED"
    assert out.get("dl008") is not None or out["context"]["blocked_reason"] == "invalid_target"