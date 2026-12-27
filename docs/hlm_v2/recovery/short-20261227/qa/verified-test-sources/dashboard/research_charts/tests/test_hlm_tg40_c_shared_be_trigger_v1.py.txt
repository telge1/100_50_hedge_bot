"""TG40-C — shared tradeable BE center for automatic LONG TP and SHORT SL (zero tick spacing)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_exit_decisions_v1 import be_between_ticks, dl007_be_tick_exit_prices
from research_charts.hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
from research_charts.hlm_expected_exit_pnl_v1 import expected_net_pnl_at_exits
from research_charts.hlm_exit_orders_v1 import tradeable_shared_be_price
from research_charts.hlm_exit_trading_stop_v1 import build_e1_full_long_tp_trading_stop, build_e2_full_short_sl_trading_stop
from research_charts.hlm_instrument_precision_v1 import prime_instrument_cache
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, replay_ledger
from research_charts.hlm_simulation_accounting_v1 import fixture_doge_cycle_b

_DOGE = {
    "symbol": "DOGEUSDT",
    "price_scale": 5,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "source": "test",
}

_TG40_BE_MATH = Decimal("0.04782847")
_TG40_SHARED = Decimal("0.04783")


@pytest.fixture(autouse=True)
def _doge_meta():
    prime_instrument_cache("DOGEUSDT", _DOGE)
    yield


def _acct_tg40(*, long_q: str = "500", short_q: str = "125") -> HlmAccountingState:
    acct = HlmAccountingState(
        hedge_setup_id="hlm-dogeusdt-tg40c",
        symbol="DOGEUSDT",
        accounting_status="ok",
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        long_avg=Decimal("0"),
        short_avg=Decimal("0"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        original_main_position_qty=Decimal("500"),
        fill_count=0,
        ledger_revision="tg40c",
        data_source="MOCK",
    )
    acct.long_qty = Decimal(long_q)
    acct.short_qty = Decimal(short_q)
    acct.long_avg = Decimal("0.04774")
    acct.short_avg = Decimal("0.05029")
    acct.fees_paid = Decimal("0.05")
    return acct


def _stub(acct: HlmAccountingState) -> dict:
    return {
        "symbol": "DOGEUSDT",
        "hedge_setup_id": acct.hedge_setup_id,
        "accounting": acct.to_dict(),
        "exit_levels": {},
    }


def test_tg40_be_both_triggers_at_shared_tradeable_center():
    acct = _acct_tg40()
    r = dl007_be_tick_exit_prices("DOGEUSDT", _TG40_BE_MATH, _stub(acct))
    assert r["ok"] is True
    assert Decimal(r["center_be_tradeable"]) == _TG40_SHARED
    assert Decimal(r["long_tp_price"]) == _TG40_SHARED
    assert Decimal(r["short_sl_price"]) == _TG40_SHARED
    assert r["long_tp_price"] == r["short_sl_price"] == r["center_be_tradeable"]


def test_zero_tick_spacing_between_automatic_defaults():
    acct = _acct_tg40()
    r = dl007_be_tick_exit_prices("DOGEUSDT", _TG40_BE_MATH, _stub(acct))
    spread = Decimal(r["long_tp_price"]) - Decimal(r["short_sl_price"])
    assert spread == Decimal("0")


def test_off_grid_be_between_ticks_hint_unchanged():
    hint = be_between_ticks("DOGEUSDT", _TG40_BE_MATH)
    assert hint["ok"] is True
    assert hint["between_ticks"] is True
    acct = _acct_tg40()
    r = dl007_be_tick_exit_prices("DOGEUSDT", _TG40_BE_MATH, _stub(acct))
    assert Decimal(r["center_be_tradeable"]) == Decimal(hint["upper_tick"])


def test_economic_nudge_raises_shared_center_when_rounded_be_net_negative():
    acct = _acct_tg40()
    stub_base = _stub(acct)
    base_center = tradeable_shared_be_price("DOGEUSDT", _TG40_BE_MATH, stub_base)
    acct.fees_paid = Decimal("0.5")
    stub_nudged = _stub(acct)
    nudged_center = tradeable_shared_be_price("DOGEUSDT", _TG40_BE_MATH, stub_nudged)
    assert base_center is not None and nudged_center is not None
    assert nudged_center >= base_center
    r = dl007_be_tick_exit_prices("DOGEUSDT", _TG40_BE_MATH, stub_nudged)
    assert Decimal(r["long_tp_price"]) == nudged_center
    assert Decimal(r["short_sl_price"]) == nudged_center


def test_expected_net_pnl_non_negative_at_shared_triggers_when_nudge_applies():
    acct = _acct_tg40()
    acct.fees_paid = Decimal("0.12")
    stub = _stub(acct)
    center = tradeable_shared_be_price("DOGEUSDT", _TG40_BE_MATH, stub)
    assert center is not None
    _, _, _, net = expected_net_pnl_at_exits(
        q_l=acct.long_qty,
        q_s=acct.short_qty,
        p_l=acct.long_avg,
        p_s=acct.short_avg,
        long_exit=center,
        short_exit=center,
        r_gross=acct.realized_gross_pnl,
        f_paid=acct.fees_paid,
        funding_net=acct.funding_net,
    )
    assert net >= Decimal("-0.00000001")


_SETUP = "hlm-sim-doge-cycle"


def test_manual_drag_override_affects_only_dragged_leg():
    acct = replay_ledger(fixture_doge_cycle_b()[:4], hedge_setup_id=_SETUP, symbol="DOGEUSDT")
    plan = plan_dynamic_be_exit_sync(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        accounting=acct,
        position_snapshot=None,
        calculated_at="2026-12-21T00:00:00Z",
        exit_levels={},
        existing_legs={},
        manual_drag_leg="long_tp",
        manual_drag_price=Decimal("0.04800"),
    )
    assert plan.get("status") == "PREPARED"
    default_sl = Decimal(str(plan["approved_decisions"]["DL-007"]["short_sl_price"]))
    long_body = ((plan.get("legs") or {}).get("long_tp") or {}).get("body") or {}
    short_body = ((plan.get("legs") or {}).get("short_sl") or {}).get("body") or {}
    assert Decimal(str(long_body["takeProfit"])) == Decimal("0.04800")
    assert Decimal(str(short_body["stopLoss"])) == default_sl


def test_exit_levels_override_one_leg_preserves_other_default():
    acct = replay_ledger(fixture_doge_cycle_b()[:4], hedge_setup_id=_SETUP, symbol="DOGEUSDT")
    plan = plan_dynamic_be_exit_sync(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        accounting=acct,
        position_snapshot=None,
        calculated_at="2026-12-21T00:00:00Z",
        exit_levels={"short_sl_price": "0.04750"},
        existing_legs={},
    )
    default_tp = Decimal(str(plan["approved_decisions"]["DL-007"]["long_tp_price"]))
    short_body = ((plan.get("legs") or {}).get("short_sl") or {}).get("body") or {}
    long_body = ((plan.get("legs") or {}).get("long_tp") or {}).get("body") or {}
    assert Decimal(str(short_body["stopLoss"])) == Decimal("0.04750")
    assert Decimal(str(long_body["takeProfit"])) == default_tp


def test_one_sided_long_only_tp_still_valid():
    acct = _acct_tg40(short_q="0")
    r = dl007_be_tick_exit_prices("DOGEUSDT", _TG40_BE_MATH, _stub(acct))
    assert r["ok"] is True
    e1 = build_e1_full_long_tp_trading_stop(
        symbol="DOGEUSDT",
        setup_id=acct.hedge_setup_id,
        take_profit=Decimal(r["long_tp_price"]),
    )
    assert e1.get("ok") is True


def test_trading_stop_short_sl_valid_at_shared_price():
    acct = _acct_tg40()
    r = dl007_be_tick_exit_prices("DOGEUSDT", _TG40_BE_MATH, _stub(acct))
    e2 = build_e2_full_short_sl_trading_stop(
        symbol="DOGEUSDT",
        setup_id=acct.hedge_setup_id,
        short_qty=acct.short_qty,
        stop_loss=Decimal(r["short_sl_price"]),
    )
    assert e2.get("ok") is True


def test_dl007_remainder_plan_still_recovers_partial_final():
    from research_charts.hlm_exit_decisions_v1 import plan_dl007_remainder_close
    from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25

    blocked = plan_dl007_remainder_close(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-tg40c",
        closed_leg="short_sl",
        remaining_leg="long",
        remaining_qty=Decimal("500"),
        last_fill_action=HEDGE_CLOSE_25,
        ws_confirmed_final=True,
    )
    assert blocked["reason"] == "partial_hedge_close_not_final"
    ok = plan_dl007_remainder_close(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-tg40c",
        closed_leg="short_sl",
        remaining_leg="long",
        remaining_qty=Decimal("500"),
        last_fill_action="HEDGE_FINAL_CLOSE",
        ws_confirmed_final=True,
    )
    assert ok["status"] == "ARMED"