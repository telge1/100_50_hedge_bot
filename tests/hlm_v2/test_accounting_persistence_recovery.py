"""Phase 3c.2 — accounting persistence, restart recovery, durable dedupe."""

from __future__ import annotations

import tempfile
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.accounting import (
    AccountingFill,
    HEDGE_CLOSE_25,
    HEDGE_FINAL_CLOSE,
    HEDGE_OPEN_50,
    MAIN_LONG_OPEN,
    MAIN_SHORT_OPEN,
    RE_HEDGE_50,
    apply_fill,
    replay_ledger,
)
from hlm.persistence import (
    AccountingPersistenceScope,
    DurableExecutionIdStore,
    IsolatedAccountingPersistencePort,
    RecoveredPositionRestEvidence,
    apply_fill_durable,
    recover_accounting_from_port,
)
from hlm.strategy.break_even import break_even_input_from_accounting, compute_combined_break_even

from research_charts.hlm_simulation_accounting_v1 import fixture_doge_cycle_b

_SYM = "DOGEUSDT"
_SETUP = "hlm-sim-doge-cycle"
_LIVE = "isolated-hlm-live"
_TG = 1


def _scope(**kw: object) -> AccountingPersistenceScope:
    base = dict(
        symbol=_SYM,
        hedge_setup_id=_SETUP,
        live_setup_id=_LIVE,
        trade_generation=_TG,
    )
    base.update(kw)
    return AccountingPersistenceScope(**base)  # type: ignore[arg-type]


def _legacy_fill_to_accounting(lf) -> AccountingFill:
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


@pytest.fixture
def port() -> IsolatedAccountingPersistencePort:
    tmp = tempfile.mkdtemp(prefix="hlm-acct-persist-")
    return IsolatedAccountingPersistencePort(root=Path(tmp))


def test_restart_replay_matches_pre_restart_be(port: IsolatedAccountingPersistencePort) -> None:
    scope = _scope()
    fills = [_legacy_fill_to_accounting(f) for f in fixture_doge_cycle_b(setup_id=_SETUP)]
    dedupe = DurableExecutionIdStore()
    state = replay_ledger(fills, hedge_setup_id=_SETUP, symbol=_SYM, data_source="WORKER")
    for f in fills:
        dedupe.mark(f.execution_id)
    doc = port.build_document(scope, fills, dedupe=dedupe, prior_revision=0)
    port.save(scope, doc)

    before_be = compute_combined_break_even(
        break_even_input_from_accounting(state),
        mark_price=Decimal("0.057"),
        calculated_at="2026-01-01T00:00:00Z",
    )

    recovered = recover_accounting_from_port(
        port,
        scope,
        rest_evidence=RecoveredPositionRestEvidence(
            trade_generation=_TG,
            rest_complete=True,
            long_qty=str(state.long_qty),
            short_qty=str(state.short_qty),
        ),
    )
    assert recovered.ok
    assert recovered.state is not None
    after_be = compute_combined_break_even(
        break_even_input_from_accounting(recovered.state),
        mark_price=Decimal("0.057"),
        calculated_at="2026-01-01T00:00:00Z",
    )
    assert before_be.to_dict() == after_be.to_dict()


def test_durable_dedupe_blocks_double_apply_after_restart(port: IsolatedAccountingPersistencePort) -> None:
    scope = _scope()
    f = _legacy_fill_to_accounting(fixture_doge_cycle_b(setup_id=_SETUP)[0])
    dedupe = DurableExecutionIdStore()
    st = replay_ledger([], hedge_setup_id=_SETUP, symbol=_SYM)
    apply_fill_durable(st, f, dedupe)
    doc = port.build_document(scope, [f], dedupe=dedupe)
    port.save(scope, doc)

    rec = recover_accounting_from_port(port, scope)
    assert rec.state is not None
    st2 = rec.state
    applied, marked = apply_fill_durable(st2, f, rec.dedupe)
    assert applied is False and marked is False
    assert st2.fill_count == rec.state.fill_count


def test_stale_trade_generation_blocked(port: IsolatedAccountingPersistencePort) -> None:
    scope = _scope()
    f = _legacy_fill_to_accounting(fixture_doge_cycle_b(setup_id=_SETUP)[0])
    dedupe = DurableExecutionIdStore()
    dedupe.mark(f.execution_id)
    doc = port.build_document(scope, [f], dedupe=dedupe)
    doc.trade_generation = 99
    port.save(scope, doc)
    rec = recover_accounting_from_port(port, scope)
    assert not rec.ok
    assert "stale_trade_generation_ledger" in rec.blockers


def test_interrupted_write_keeps_prior_or_blocks(port: IsolatedAccountingPersistencePort) -> None:
    scope = _scope()
    f = _legacy_fill_to_accounting(fixture_doge_cycle_b(setup_id=_SETUP)[0])
    dedupe = DurableExecutionIdStore()
    dedupe.mark(f.execution_id)
    doc = port.build_document(scope, [f], dedupe=dedupe)
    port.simulate_interrupted_write(scope, doc)
    rec = recover_accounting_from_port(port, scope)
    assert not rec.ok or rec.document is None
    assert rec.document is None
    assert "interrupted_write_no_committed_ledger" in rec.blockers


def test_incomplete_rest_blocks_current(port: IsolatedAccountingPersistencePort) -> None:
    scope = _scope()
    fills = [_legacy_fill_to_accounting(f) for f in fixture_doge_cycle_b(setup_id=_SETUP)[:2]]
    dedupe = DurableExecutionIdStore()
    for f in fills:
        dedupe.mark(f.execution_id)
    state = replay_ledger(fills, hedge_setup_id=_SETUP, symbol=_SYM)
    port.save(scope, port.build_document(scope, fills, dedupe=dedupe))
    rec = recover_accounting_from_port(
        port,
        scope,
        rest_evidence=RecoveredPositionRestEvidence(
            trade_generation=_TG,
            rest_complete=False,
            long_qty=str(state.long_qty),
            short_qty=str(state.short_qty),
        ),
    )
    assert not rec.ok
    assert "rest_evidence_incomplete" in rec.blockers


def test_pending_accounting_flag_surfaces(port: IsolatedAccountingPersistencePort) -> None:
    scope = _scope()
    f = _legacy_fill_to_accounting(fixture_doge_cycle_b(setup_id=_SETUP)[0])
    dedupe = DurableExecutionIdStore()
    dedupe.mark(f.execution_id)
    doc = port.build_document(
        scope,
        [f],
        dedupe=dedupe,
        execution_accounting_pending={"hedge_close_25": True},
    )
    port.save(scope, doc)
    rec = recover_accounting_from_port(
        port,
        scope,
        rest_evidence=RecoveredPositionRestEvidence(trade_generation=_TG, rest_complete=True),
    )
    assert any(b.startswith("execution_accounting_pending:") for b in rec.blockers)


@pytest.mark.parametrize("primary", ["long", "short"])
def test_mirrored_short_primary_cycle_restart(port: IsolatedAccountingPersistencePort, primary: str) -> None:
    scope = _scope()
    if primary == "long":
        fills = [_legacy_fill_to_accounting(f) for f in fixture_doge_cycle_b(setup_id=_SETUP)]
    else:
        sid = "hlm-short-primary"
        scope = _scope(hedge_setup_id=sid)
        fills = [
            AccountingFill(
                hedge_setup_id=sid,
                symbol=_SYM,
                execution_id="sp-1",
                order_id="o1",
                order_link_id=None,
                timestamp="t1",
                side="Sell",
                position_idx=2,
                action=MAIN_SHORT_OPEN,
                qty=Decimal("10000"),
                fill_price=Decimal("0.06"),
                fee=None,
                fee_currency="USDT",
                data_source="TEST",
            ),
            AccountingFill(
                hedge_setup_id=sid,
                symbol=_SYM,
                execution_id="sp-2",
                order_id="o2",
                order_link_id=None,
                timestamp="t2",
                side="Buy",
                position_idx=1,
                action=HEDGE_OPEN_50,
                qty=Decimal("5000"),
                fill_price=Decimal("0.058"),
                fee=None,
                fee_currency="USDT",
                data_source="TEST",
            ),
            AccountingFill(
                hedge_setup_id=sid,
                symbol=_SYM,
                execution_id="sp-3",
                order_id="o3",
                order_link_id=None,
                timestamp="t3",
                side="Sell",
                position_idx=1,
                action=HEDGE_CLOSE_25,
                qty=Decimal("2500"),
                fill_price=Decimal("0.055"),
                fee=None,
                fee_currency="USDT",
                data_source="TEST",
            ),
            AccountingFill(
                hedge_setup_id=sid,
                symbol=_SYM,
                execution_id="sp-4",
                order_id="o4",
                order_link_id=None,
                timestamp="t4",
                side="Buy",
                position_idx=1,
                action=RE_HEDGE_50,
                qty=Decimal("2500"),
                fill_price=Decimal("0.054"),
                fee=None,
                fee_currency="USDT",
                data_source="TEST",
            ),
            AccountingFill(
                hedge_setup_id=sid,
                symbol=_SYM,
                execution_id="sp-5",
                order_id="o5",
                order_link_id=None,
                timestamp="t5",
                side="Sell",
                position_idx=1,
                action=HEDGE_FINAL_CLOSE,
                qty=Decimal("5000"),
                fill_price=Decimal("0.053"),
                fee=None,
                fee_currency="USDT",
                data_source="TEST",
            ),
        ]
    dedupe = DurableExecutionIdStore()
    for fill in fills:
        dedupe.mark(fill.execution_id)
    state = replay_ledger(fills, hedge_setup_id=scope.hedge_setup_id, symbol=_SYM)
    port.save(scope, port.build_document(scope, fills, dedupe=dedupe))
    before = compute_combined_break_even(
        break_even_input_from_accounting(state),
        mark_price=Decimal("0.057"),
        calculated_at="t",
    )
    rec = recover_accounting_from_port(
        port,
        scope,
        rest_evidence=RecoveredPositionRestEvidence(
            trade_generation=_TG,
            rest_complete=True,
            long_qty=str(state.long_qty),
            short_qty=str(state.short_qty),
        ),
    )
    assert rec.ok and rec.state
    after = compute_combined_break_even(
        break_even_input_from_accounting(rec.state),
        mark_price=Decimal("0.057"),
        calculated_at="t",
    )
    assert before.to_dict() == after.to_dict()