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
    MAIN_LONG_CLOSE,
    MAIN_LONG_OPEN,
    MAIN_SHORT_CLOSE,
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


def _s516_fill(sid: str, eid: str, oid: str, ts: str, side: str, idx: int, action: str,
               qty: str, px: str) -> AccountingFill:
    return AccountingFill(
        hedge_setup_id=sid, symbol=_SYM, execution_id=eid, order_id=oid,
        order_link_id=None, timestamp=ts, side=side, position_idx=idx,
        action=action, qty=Decimal(qty), fill_price=Decimal(px), fee=None,
        fee_currency="USDT", data_source="TEST",
    )


def test_main_short_close_persist_reload_and_durable_dedupe(
    port: IsolatedAccountingPersistencePort,
) -> None:
    """§5.16: MAIN_SHORT_CLOSE (short_tp) + HEDGE_FINAL_CLOSE (long_sl) survive reload."""
    sid = "hlm-short-s516"
    scope = _scope(hedge_setup_id=sid)
    fills = [
        _s516_fill(sid, "s516-1", "so1", "t1", "Sell", 2, MAIN_SHORT_OPEN, "10000", "0.06"),
        _s516_fill(sid, "s516-2", "so2", "t2", "Buy", 1, HEDGE_OPEN_50, "5000", "0.058"),
        _s516_fill(sid, "s516-3", "so3", "t3", "Buy", 2, MAIN_SHORT_CLOSE, "4000", "0.055"),
        _s516_fill(sid, "s516-4", "so4", "t4", "Sell", 1, HEDGE_FINAL_CLOSE, "5000", "0.061"),
    ]
    dedupe = DurableExecutionIdStore()
    state = replay_ledger([], hedge_setup_id=sid, symbol=_SYM)
    for f in fills:
        applied, _marked = apply_fill_durable(state, f, dedupe)
        assert applied is True
    port.save(scope, port.build_document(scope, fills, dedupe=dedupe))
    rec = recover_accounting_from_port(
        port, scope,
        rest_evidence=RecoveredPositionRestEvidence(
            trade_generation=_TG, rest_complete=True,
            long_qty=str(state.long_qty), short_qty=str(state.short_qty),
        ),
    )
    assert rec.ok and rec.state is not None
    for field in ("long_qty", "short_qty", "realized_gross_pnl", "fees_paid", "fill_count"):
        assert getattr(rec.state, field) == getattr(state, field), field
    assert rec.state.short_qty == Decimal("6000") and rec.state.long_qty == Decimal("0")
    applied, marked = apply_fill_durable(rec.state, fills[2], rec.dedupe)
    assert applied is False and marked is False
    assert rec.state.fill_count == state.fill_count