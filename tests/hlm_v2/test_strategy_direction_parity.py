"""Mirrored LONG/SHORT strategy calculator parity (shared formulas + DirectionProfile)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from hlm.core.direction import (
    LONG_PRIMARY_PROFILE,
    SHORT_PRIMARY_PROFILE,
    planned_close_rest_trigger_direction,
    planned_initial_hedge_open_trigger_direction,
    planned_partial_hedge_tp_trigger_direction,
    planned_rehedge_trigger_direction,
)
from hlm.strategy.break_even import BreakEvenAccountingInput, compute_combined_break_even
from hlm.strategy.close_rest import CloseRestQtyInput, compute_close_rest_order_qty
from hlm.strategy.entry import EntryQtyResolveInput, resolve_main_open_qty
from hlm.strategy.hedge import emergency_hedge_gap_qty, emergency_hedge_qty, primary_hedge_open_qty
from hlm.strategy.partial_tp import partial_close_primary_q0_qty
from hlm.strategy.rehedge import InitialRehedgeQtyInput, compute_initial_rehedge_qty, re_hedge_target_qty

_Q0 = Decimal("500")
_HEDGE = Decimal("250")
_PARTIAL = Decimal("125")
_STEP = Decimal("1")


def _entry_inp(*, primary_side: str, long_qty: Decimal, short_qty: Decimal) -> EntryQtyResolveInput:
    return EntryQtyResolveInput(
        planned_q0=_Q0,
        long_qty=long_qty,
        short_qty=short_qty,
        variant="A",
        qty_step=_STEP,
        primary_side=primary_side,
    )


def test_direction_profile_initial_tp_binding() -> None:
    assert LONG_PRIMARY_PROFILE.initial_tp_hedge_action == "initial_long_tp"
    assert LONG_PRIMARY_PROFILE.initial_tp_strategy_price_key == "initial_long_tp_price"
    assert LONG_PRIMARY_PROFILE.initial_tp_exit_leg_key == "long_tp"
    assert LONG_PRIMARY_PROFILE.primary_position_idx == 1
    assert SHORT_PRIMARY_PROFILE.initial_tp_hedge_action == "initial_short_tp"
    assert SHORT_PRIMARY_PROFILE.initial_tp_strategy_price_key == "initial_short_tp_price"
    assert SHORT_PRIMARY_PROFILE.initial_tp_exit_leg_key == "short_tp"
    assert SHORT_PRIMARY_PROFILE.primary_position_idx == 2


def test_reference_f1_f2_symmetric_on_q0() -> None:
    assert primary_hedge_open_qty(_Q0, step=_STEP) == _HEDGE
    assert partial_close_primary_q0_qty(_Q0, step=_STEP) == _PARTIAL


def test_reference_long_primary_hedge_lifecycle_qtys() -> None:
    assert re_hedge_target_qty(_Q0, _HEDGE, step=_STEP) == Decimal("0")
    assert re_hedge_target_qty(_Q0, _PARTIAL, step=_STEP) == _PARTIAL
    long_after_ptp = Decimal("500")
    short_after_ptp = _HEDGE - _PARTIAL
    out = compute_close_rest_order_qty(
        CloseRestQtyInput.for_primary_side(
            long_qty=long_after_ptp,
            short_qty=short_after_ptp,
            primary_side="long",
            qty_step=_STEP,
        )
    )
    assert out["ok"] is True
    assert out["qty"] == _PARTIAL


def test_reference_short_primary_mirrored_hedge_lifecycle_qtys() -> None:
    assert re_hedge_target_qty(_Q0, _HEDGE, step=_STEP) == Decimal("0")
    rh = compute_initial_rehedge_qty(
        InitialRehedgeQtyInput(
            long_qty=_HEDGE - _PARTIAL,
            short_qty=_Q0,
            pending_partial_tp=Decimal("0"),
            primary_side="short",
            qty_step=_STEP,
        )
    )
    assert rh["ok"] is True
    assert rh["qty"] == _PARTIAL
    out = compute_close_rest_order_qty(
        CloseRestQtyInput.for_primary_side(
            long_qty=_HEDGE - _PARTIAL,
            short_qty=_Q0,
            primary_side="short",
            qty_step=_STEP,
        )
    )
    assert out["ok"] is True
    assert out["qty"] == _PARTIAL


def test_reference_long_primary_initial_rehedge_after_partial() -> None:
    rh = compute_initial_rehedge_qty(
        InitialRehedgeQtyInput(
            long_qty=_Q0,
            short_qty=_HEDGE - _PARTIAL,
            pending_partial_tp=Decimal("0"),
            primary_side="long",
            qty_step=_STEP,
        )
    )
    assert rh["ok"] is True
    assert rh["qty"] == _PARTIAL


def test_entry_open_explicit_direction_both_profiles() -> None:
    long_res = resolve_main_open_qty(_entry_inp(primary_side="long", long_qty=Decimal("0"), short_qty=Decimal("0")))
    short_res = resolve_main_open_qty(_entry_inp(primary_side="short", long_qty=Decimal("0"), short_qty=Decimal("0")))
    assert long_res["ok"] and long_res["qty"] == _Q0
    assert short_res["ok"] and short_res["qty"] == _Q0


def test_trigger_mappings_mirrored_via_profile() -> None:
    assert planned_initial_hedge_open_trigger_direction(LONG_PRIMARY_PROFILE) == "down"
    assert planned_initial_hedge_open_trigger_direction(SHORT_PRIMARY_PROFILE) == "up"
    assert planned_partial_hedge_tp_trigger_direction(LONG_PRIMARY_PROFILE) == "down"
    assert planned_partial_hedge_tp_trigger_direction(SHORT_PRIMARY_PROFILE) == "up"
    assert planned_rehedge_trigger_direction(LONG_PRIMARY_PROFILE) == "down"
    assert planned_close_rest_trigger_direction(LONG_PRIMARY_PROFILE) == "up"
    assert planned_close_rest_trigger_direction(SHORT_PRIMARY_PROFILE) == "down"


def test_emergency_hedge_long_primary_reference_via_bridge() -> None:
    """LONG-primary bridge: physical long=500, short=250 → gap 250."""
    assert emergency_hedge_qty(Decimal("500"), Decimal("250"), step=_STEP) == Decimal("250")


def test_emergency_hedge_gap_mirrored_primary_roles() -> None:
    assert emergency_hedge_gap_qty(_Q0, _HEDGE, step=_STEP) == Decimal("250")


def test_emergency_hedge_gap_equal_and_over_hedged() -> None:
    assert emergency_hedge_gap_qty(_Q0, _Q0, step=_STEP) == Decimal("0")
    assert emergency_hedge_gap_qty(_HEDGE, _Q0, step=_STEP) == Decimal("0")


def test_emergency_hedge_gap_step_rounding_matches_baseline() -> None:
    assert emergency_hedge_gap_qty(Decimal("49.9"), Decimal("10"), step=Decimal("10")) == Decimal("30")


def test_break_even_direction_neutral_on_physical_legs() -> None:
    """BE uses physical long/short legs — same formula for either primary bias."""
    acct = BreakEvenAccountingInput(
        ledger_revision="t",
        accounting_status="ok",
        long_qty=Decimal("500"),
        short_qty=Decimal("250"),
        long_avg=Decimal("0.10"),
        short_avg=Decimal("0.11"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
    )
    be = compute_combined_break_even(acct, mark_price=Decimal("0.105"), calculated_at="t")
    assert be.calculation_status == "ok"
    assert be.price is not None and be.price > 0


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_close_rest_for_primary_side_factory(primary_side: str) -> None:
    if primary_side == "long":
        inp = CloseRestQtyInput.for_primary_side(
            long_qty=_Q0, short_qty=_PARTIAL, primary_side="long", qty_step=_STEP
        )
        assert inp.short_primary is False
    else:
        inp = CloseRestQtyInput.for_primary_side(
            long_qty=_PARTIAL, short_qty=_Q0, primary_side="short", qty_step=_STEP
        )
        assert inp.short_primary is True