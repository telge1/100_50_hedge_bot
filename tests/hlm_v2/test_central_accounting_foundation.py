"""Phase 3c.1 — central accounting foundation (legacy ledger parity + BE)."""

from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest

from hlm.accounting import (
    AccountingFill,
    AccountingState,
    HEDGE_CLOSE_25,
    HEDGE_FINAL_CLOSE,
    HEDGE_OPEN_50,
    MAIN_LONG_OPEN,
    MAIN_SHORT_OPEN,
    RE_HEDGE_50,
    apply_fill,
    replay_ledger,
    resolve_fill_fee,
)
from hlm.reconciliation import ExecutionCorrelationKey, ExecutionIdentityRegistry, ReconciliationScope
from hlm.strategy.break_even import break_even_input_from_accounting, compute_combined_break_even

from research_charts.hlm_combined_be_v1 import compute_combined_be
from research_charts.hlm_position_model_v1 import HlmPositionSnapshot, utc_now_iso
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger as legacy_replay
from research_charts.hlm_simulation_accounting_v1 import cycle_b_state_after_step, fixture_doge_cycle_b

_SYM = "DOGEUSDT"
_SETUP = "hlm-sim-doge-cycle"


def _fill(**kw: object) -> AccountingFill:
    base = dict(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        execution_id="e-default",
        order_id="o1",
        order_link_id=None,
        timestamp="2026-01-01T00:00:00Z",
        side="Buy",
        position_idx=1,
        action=MAIN_LONG_OPEN,
        qty=Decimal("1000"),
        fill_price=Decimal("0.1"),
        fee=None,
        fee_currency="USDT",
        data_source="TEST",
        funding_delta=Decimal("0"),
    )
    base.update(kw)
    return AccountingFill(**base)  # type: ignore[arg-type]


def _legacy_fill(f: AccountingFill) -> HlmSetupFill:
    return HlmSetupFill(
        hedge_setup_id=f.hedge_setup_id,
        symbol=f.symbol,
        execution_id=f.execution_id,
        order_id=f.order_id,
        order_link_id=f.order_link_id,
        timestamp=f.timestamp,
        side=f.side,
        position_idx=f.position_idx,
        action=f.action,
        qty=f.qty,
        fill_price=f.fill_price,
        fee=f.fee,
        fee_currency=f.fee_currency,
        data_source=f.data_source,
        funding_delta=f.funding_delta,
    )


def test_cycle_b_matches_legacy_replay() -> None:
    legacy_fills = fixture_doge_cycle_b(setup_id=_SETUP)
    modular = replay_ledger(
        [_fill_from_legacy(lf) for lf in legacy_fills],
        hedge_setup_id=_SETUP,
        symbol=_SYM,
    )
    legacy = legacy_replay(legacy_fills, hedge_setup_id=_SETUP, symbol=_SYM)
    assert modular.to_dict() == legacy.to_dict()


def _fill_from_legacy(lf: HlmSetupFill) -> AccountingFill:
    return AccountingFill(
        hedge_setup_id=lf.hedge_setup_id,
        symbol=lf.symbol,
        execution_id=lf.execution_id,
        order_id=lf.order_id,
        order_link_id=lf.order_link_id,
        timestamp=lf.timestamp,
        side=lf.side,
        position_idx=lf.position_idx,
        action=lf.action,
        qty=lf.qty,
        fill_price=lf.fill_price,
        fee=lf.fee,
        fee_currency=lf.fee_currency,
        data_source=lf.data_source,
        funding_delta=lf.funding_delta,
    )


def test_duplicate_exec_id_idempotent_no_double_pnl() -> None:
    f = _fill(execution_id="dup-1", qty=Decimal("10000"), fill_price=Decimal("0.06"))
    state = replay_ledger([], hedge_setup_id=_SETUP, symbol=_SYM)
    seen: set[str] = set()
    assert apply_fill(state, f, seen=seen) is True
    snap = state.realized_gross_pnl, state.fees_paid, state.fill_count
    assert apply_fill(state, f, seen=seen) is False
    assert (state.realized_gross_pnl, state.fees_paid, state.fill_count) == snap


def test_exchange_fee_preserved_but_accounting_uses_conservative_rate() -> None:
    f = _fill(fee=Decimal("1.5"), qty=Decimal("1000"), fill_price=Decimal("0.1"))
    assert f.exchange_reported_fee == Decimal("1.5")
    assert resolve_fill_fee(f) == Decimal("0.05500000")
    state = replay_ledger([f], hedge_setup_id=_SETUP, symbol=_SYM)
    assert state.fees_paid == Decimal("0.05500000")


def test_funding_delta_accumulates() -> None:
    f = _fill(execution_id="f1", funding_delta=Decimal("0.25"))
    state = replay_ledger([f], hedge_setup_id=_SETUP, symbol=_SYM)
    assert state.funding_net == Decimal("0.25")


def test_modular_be_matches_legacy_after_cycle_b_step6() -> None:
    st = cycle_b_state_after_step(6)
    snap = HlmPositionSnapshot(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        data_source="SIMULATION",
        bias="long",
        snapshot_timestamp=utc_now_iso(),
        long_position=None,
        short_position=None,
        mark_price=Decimal("0.057000"),
        original_main_position_qty=Decimal("10000"),
        snapshot_status="active",
    )
    at = utc_now_iso()
    legacy_be = compute_combined_be(st, snap, calculated_at=at)
    modular_be = compute_combined_break_even(
        break_even_input_from_accounting(st),
        mark_price=snap.mark_price,
        calculated_at=at,
    )
    assert legacy_be.to_dict() == modular_be.to_dict()


def test_reconciliation_duplicate_does_not_block_first_accounting_apply() -> None:
    scope = ReconciliationScope(symbol=_SYM, live_setup_id="live", trade_generation=1)
    reg = ExecutionIdentityRegistry()
    fill = _fill(execution_id="exec-a", action=HEDGE_OPEN_50, position_idx=2, side="Sell", qty=Decimal("5000"))
    state = replay_ledger([], hedge_setup_id=_SETUP, symbol=_SYM)
    seen: set[str] = set()

    from hlm.exchange.bybit.rest.models import ExecutionSnapshot

    row = ExecutionSnapshot(
        symbol=_SYM,
        order_id="o1",
        order_link_id="",
        execution_id="exec-a",
        side="Sell",
        position_idx=2,
        exec_price=fill.fill_price,
        exec_qty=fill.qty,
        exec_value=None,
        exec_fee=Decimal("0.1"),
        fee_currency="USDT",
        exec_time_ms="1",
        exec_type="Trade",
        is_maker=False,
        order_status="Filled",
        cum_exec_qty=fill.qty,
        raw={},
    )
    ev = reg.evaluate_execution(scope, row, leg_role=None)
    assert ev.duplicate_of_prior is False
    assert apply_fill(state, fill, seen=seen) is True

    ev2 = reg.evaluate_execution(scope, row, leg_role=None)
    assert ev2.duplicate_of_prior is True
    before = state.to_dict()
    assert apply_fill(state, fill, seen=seen) is False
    assert state.to_dict() == before


def _short_primary_cycle() -> list[AccountingFill]:
    s = "hlm-short-primary"
    return [
        _fill(
            hedge_setup_id=s,
            execution_id="sp-1",
            action=MAIN_SHORT_OPEN,
            side="Sell",
            position_idx=2,
            qty=Decimal("10000"),
            fill_price=Decimal("0.060000"),
            timestamp="2026-02-01T00:00:00Z",
        ),
        _fill(
            hedge_setup_id=s,
            execution_id="sp-2",
            action=HEDGE_OPEN_50,
            side="Buy",
            position_idx=1,
            qty=Decimal("5000"),
            fill_price=Decimal("0.058000"),
            timestamp="2026-02-01T00:01:00Z",
        ),
        _fill(
            hedge_setup_id=s,
            execution_id="sp-3",
            action=HEDGE_CLOSE_25,
            side="Sell",
            position_idx=1,
            qty=Decimal("2500"),
            fill_price=Decimal("0.055000"),
            timestamp="2026-02-01T00:02:00Z",
        ),
        _fill(
            hedge_setup_id=s,
            execution_id="sp-4",
            action=RE_HEDGE_50,
            side="Buy",
            position_idx=1,
            qty=Decimal("2500"),
            fill_price=Decimal("0.054000"),
            timestamp="2026-02-01T00:03:00Z",
        ),
        _fill(
            hedge_setup_id=s,
            execution_id="sp-5",
            action=HEDGE_FINAL_CLOSE,
            side="Sell",
            position_idx=1,
            qty=Decimal("5000"),
            fill_price=Decimal("0.053000"),
            timestamp="2026-02-01T00:04:00Z",
        ),
    ]


@pytest.mark.parametrize("primary", ["long", "short"])
def test_mirrored_lifecycle_produces_consistent_ledger(primary: str) -> None:
    if primary == "long":
        fills = [_fill_from_legacy(f) for f in fixture_doge_cycle_b(setup_id=_SETUP)]
        setup = _SETUP
    else:
        fills = _short_primary_cycle()
        setup = "hlm-short-primary"
    state = replay_ledger(fills, hedge_setup_id=setup, symbol=_SYM)
    assert state.fill_count == len(fills)
    assert state.long_qty >= 0 and state.short_qty >= 0
    be = compute_combined_break_even(
        break_even_input_from_accounting(state),
        mark_price=Decimal("0.057"),
        calculated_at="2026-01-01T00:00:00Z",
    )
    assert be.accounting_status == "ok"


def test_baseline_byte_identical_setup_ledger_module() -> None:
    from tests.hlm_v2.baseline_oracle.materialize import baseline_byte_identical

    assert baseline_byte_identical("dashboard/research_charts/hlm_setup_ledger_v1.py") is False