"""Phase 3d.2 — integrated PA + reconciliation + accounting + central state derivation."""

from __future__ import annotations

import asyncio
import copy
import json
import tempfile
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.accounting import (
    AccountingFill,
    HEDGE_OPEN_50,
    MAIN_LONG_OPEN,
    apply_fill,
    replay_ledger,
)
from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE
from hlm.core.fee_policy import CONSERVATIVE_TAKER_FEE_RATE
from hlm.core.state_machine.constants import (
    S3_LONG_CONFIRMED,
    S3_SHORT_CONFIRMED,
    S5_HEDGE_CONFIRMED,
    S7_PARTIAL_TP_COMPLETE,
    S8_HEDGE_CYCLE_ACTIVE,
    S9_EXIT_RECONCILIATION,
    S10_COMPLETED,
)
from hlm.exchange.bybit.websocket.private import notification_from_normalized, normalize_private_ws_message
from hlm.persistence import (
    AccountingPersistenceScope,
    DurableExecutionIdStore,
    IsolatedAccountingPersistencePort,
    RecoveredPositionRestEvidence,
    recover_accounting_from_port,
)
from hlm.reconciliation.contracts import ReconciliationScope
from hlm.reconciliation.evidence_models import CentralReconciliationEvidence
from hlm.positions import CentralPositionAuthority
from hlm.positions.constants import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from hlm.reconciliation import (
    CentralReconciliationEvaluator,
    ExecutionIdentityRegistry,
    IntegratedCentralStateComposeRequest,
    IntegratedCentralStateComposer,
    IntegratedCentralStateScope,
    IsolatedPrivateWsRestWorkerHarness,
    ReconciliationIntegrationPlan,
    WsRestConfirmationStatus,
)
from hlm.core.direction.profile import profile_for_side
from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_FILLED,
    HEDGE_FILLED,
    REHEDGE_ACTIVE,
    TP_ACTIVE,
    TP_FILLED,
)

from tests.hlm_v2.test_central_reconciliation_ws_rest_integration import (
    _key,
    _open_orders_for_idx,
    _order_fill_ws_line,
)
from tests.hlm_v2.test_central_state_machine_foundation import _long_base, _short_base

_SYM = "DOGEUSDT"
_LIVE = "isolated-hlm-live"
_SETUP = "hlm-sim-doge-cycle"
_TG = 1


def _scope(**kw: object) -> IntegratedCentralStateScope:
    base = dict(
        symbol=_SYM,
        live_setup_id=_LIVE,
        trade_generation=_TG,
        account_scope="default",
        primary_side="long",
        state_revision=1,
        correlation_id="corr-int-1",
    )
    base.update(kw)
    return IntegratedCentralStateScope(**base)  # type: ignore[arg-type]


@pytest.fixture
def composer() -> IntegratedCentralStateComposer:
    return IntegratedCentralStateComposer()


@pytest.mark.parametrize(
    "base_fn,primary,confirmed",
    [
        (_long_base, "long", S3_LONG_CONFIRMED),
        (_short_base, "short", S3_SHORT_CONFIRMED),
    ],
)
def test_mirrored_primary_confirmation_via_compose(
    composer: IntegratedCentralStateComposer,
    base_fn,
    primary: str,
    confirmed: str,
) -> None:
    doc = base_fn()
    profile = LONG_PRIMARY_PROFILE if primary == "long" else SHORT_PRIMARY_PROFILE
    snap = composer.compose(
        IntegratedCentralStateComposeRequest(
            scope=_scope(primary_side=primary),
            session_doc=doc,
            direction_profile=profile,
        )
    )
    assert snap.main_state == confirmed
    assert snap.trading_authorization_eligible is False
    assert snap.lifecycle_confirmation_eligible is True


def test_hedge_and_partial_tp_progression(composer: IntegratedCentralStateComposer) -> None:
    s5 = _long_base(
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
        }
    )
    assert composer.compose(IntegratedCentralStateComposeRequest(scope=_scope(), session_doc=s5)).main_state == S5_HEDGE_CONFIRMED

    s7 = _long_base(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
        },
    )
    assert composer.compose(IntegratedCentralStateComposeRequest(scope=_scope(), session_doc=s7)).main_state == S7_PARTIAL_TP_COMPLETE


def test_close_rest_and_rehedge_concurrent_s8(composer: IntegratedCentralStateComposer) -> None:
    doc = _long_base(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
            "close_rest_state": CLOSE_REST_ACTIVE,
            "rehedge_state": REHEDGE_ACTIVE,
        },
    )
    snap = composer.compose(IntegratedCentralStateComposeRequest(scope=_scope(), session_doc=doc))
    assert snap.main_state == S8_HEDGE_CYCLE_ACTIVE


def test_close_rest_filled_before_rehedge(composer: IntegratedCentralStateComposer) -> None:
    doc = _long_base(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
            "close_rest_state": CLOSE_REST_FILLED,
            "close_rest_done": True,
            "rehedge_state": REHEDGE_ACTIVE,
        },
    )
    assert composer.compose(IntegratedCentralStateComposeRequest(scope=_scope(), session_doc=doc)).main_state == S8_HEDGE_CYCLE_ACTIVE


def test_repeated_hedge_cycle_counter(composer: IntegratedCentralStateComposer) -> None:
    doc = _long_base(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
            "close_rest_state": CLOSE_REST_FILLED,
            "close_rest_done": True,
            "rehedge_state": REHEDGE_ACTIVE,
            "hedge_cycle_count": 3,
        },
    )
    assert composer.compose(IntegratedCentralStateComposeRequest(scope=_scope(), session_doc=doc)).main_state == S8_HEDGE_CYCLE_ACTIVE


def test_exit_reconciliation_and_s10_gate(composer: IntegratedCentralStateComposer) -> None:
    s9 = _long_base(
        accounting={"long_qty": "0", "short_qty": "50"},
        position_authority={
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "50",
        },
    )
    snap9 = composer.compose(IntegratedCentralStateComposeRequest(scope=_scope(), session_doc=s9))
    assert snap9.main_state == S9_EXIT_RECONCILIATION
    assert snap9.main_state != S10_COMPLETED


def test_lifecycle_ineligible_is_not_trading_auth(composer: IntegratedCentralStateComposer) -> None:
    from hlm.persistence.recovery import AccountingRecoveryResult

    doc = _long_base()
    bad = AccountingRecoveryResult(
        ok=False,
        state=None,
        fills=(),
        dedupe=DurableExecutionIdStore(),
        document=None,
        blockers=("interrupted_write_no_committed_ledger",),
    )
    snap = composer.compose(
        IntegratedCentralStateComposeRequest(scope=_scope(), session_doc=doc, accounting_recovery=bad)
    )
    assert snap.lifecycle_confirmation_eligible is False
    assert snap.trading_authorization_eligible is False
    assert "accounting_recovery_incomplete" in snap.evidence_blockers


def test_scope_trade_generation_mismatch_blocks_confirmation(composer: IntegratedCentralStateComposer) -> None:
    doc = _long_base(live_setup_id=_LIVE, trade_generation=_TG)
    recon = CentralReconciliationEvidence(
        scope=ReconciliationScope(
            symbol=_SYM,
            live_setup_id=_LIVE,
            trade_generation=99,
            account_scope="default",
        ),
    )
    snap = composer.compose(
        IntegratedCentralStateComposeRequest(
            scope=_scope(),
            session_doc=doc,
            reconciliation_evidence=recon,
        )
    )
    assert "scope_reconciliation_trade_generation_mismatch" in snap.scope_alignment_blockers
    assert snap.lifecycle_confirmation_eligible is False


def test_conservative_fee_policy_on_accounting_overlay(composer: IntegratedCentralStateComposer) -> None:
    fill = AccountingFill(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        execution_id="e1",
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
    )
    seen: set[str] = set()
    state = replay_ledger([], hedge_setup_id=_SETUP, symbol=_SYM)
    apply_fill(state, fill, seen=seen)
    expected_fee = Decimal("1000") * Decimal("0.1") * CONSERVATIVE_TAKER_FEE_RATE
    assert state.fees_paid == expected_fee
    doc = _long_base(accounting=state.to_dict())
    snap = composer.compose(
        IntegratedCentralStateComposeRequest(
            scope=_scope(),
            session_doc=doc,
            accounting_state=state,
        )
    )
    assert Decimal(snap.fees_paid or "0") == expected_fee
    assert snap.ledger_revision == state.ledger_revision


def test_restart_recovery_wired_to_compose() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="hlm-sm-int-acct-"))
    port = IsolatedAccountingPersistencePort(root=tmp)
    acct_scope = AccountingPersistenceScope(
        symbol=_SYM,
        hedge_setup_id=_SETUP,
        live_setup_id=_LIVE,
        trade_generation=_TG,
    )
    fill = AccountingFill(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        execution_id="e-rec",
        order_id="o1",
        order_link_id=None,
        timestamp="2026-01-01T00:00:00Z",
        side="Sell",
        position_idx=2,
        action=HEDGE_OPEN_50,
        qty=Decimal("250"),
        fill_price=Decimal("0.1"),
        fee=None,
        fee_currency="USDT",
        data_source="TEST",
    )
    dedupe = DurableExecutionIdStore()
    doc = port.build_document(acct_scope, [fill], dedupe=dedupe)
    port.save(acct_scope, doc)
    recovered = recover_accounting_from_port(
        port,
        acct_scope,
        rest_evidence=RecoveredPositionRestEvidence(
            trade_generation=_TG,
            rest_complete=True,
            long_qty="0",
            short_qty="250",
        ),
    )
    assert recovered.ok
    doc = _long_base(
        accounting=recovered.state.to_dict() if recovered.state else {},
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
        },
    )
    snap = IntegratedCentralStateComposer().compose(
        IntegratedCentralStateComposeRequest(
            scope=_scope(),
            session_doc=doc,
            accounting_recovery=recovered,
            accounting_scope=acct_scope,
        )
    )
    assert snap.main_state == S5_HEDGE_CONFIRMED
    assert snap.ledger_revision is not None


@pytest.fixture
def authority() -> CentralPositionAuthority:
    pa = CentralPositionAuthority()
    pa.clear()
    yield pa
    pa.clear()


@pytest.fixture
def evaluator() -> CentralReconciliationEvaluator:
    reg = ExecutionIdentityRegistry()
    ev = CentralReconciliationEvaluator(execution_registry=reg)
    yield ev
    reg.clear()


def test_harness_emits_integrated_snapshot(
    authority: CentralPositionAuthority,
    evaluator: CentralReconciliationEvaluator,
) -> None:
    from tests.hlm_v2.test_position_authority_ws_rest_integration import _fake_positions
    from tests.hlm_v2.test_reconciliation_isolated_private_ws_worker_integration import (
        _SeqTransport,
        _noop_sleep,
    )

    session_holder: dict = _long_base(state_revision=3, live_setup_id=_LIVE, trade_generation=_TG)

    async def _run() -> None:
        inner = _fake_positions("500", "0")
        transport = _SeqTransport(inner, open_orders_seq=[_open_orders_for_idx(1)])
        harness = IsolatedPrivateWsRestWorkerHarness(
            transport=transport,  # type: ignore[arg-type]
            symbols=(_SYM,),
            primary_side="long",
            enabled=True,
            async_sleep=_noop_sleep,
            live_setup_id=_LIVE,
            trade_generation=_TG,
            position_authority=authority,
            reconciliation_evaluator=evaluator,
            reconciliation_plan=lambda _ev: ReconciliationIntegrationPlan(order_keys=(_key(idx=1),)),
            direction_profile=profile_for_side("long"),
            central_state_composer=IntegratedCentralStateComposer(),
            integrated_state_context=lambda _ev: (
                copy.deepcopy(session_holder),
                int(session_holder["state_revision"]),
            ),
        )
        norm = normalize_private_ws_message(
            json.loads(_order_fill_ws_line(idx=1)),
            connection_instance_id=harness.connection_instance_id,
            connection_generation=1,
            active_connection_generation=1,
            received_at_mono=1.0,
            received_at_utc_iso="t",
        )
        await harness._confirmation_stack(1).deliver(notification_from_normalized(norm))

        assert harness.receipt.integrated_state_snapshots
        snap = harness.receipt.integrated_state_snapshots[-1]
        assert snap.scope.state_revision == 3
        assert snap.scope.correlation_id
        assert snap.trading_authorization_eligible is False
        assert harness.receipt.evidence[-1].status == WsRestConfirmationStatus.CONFIRMED

    asyncio.run(_run())


def test_harness_stale_ledger_blocks_lifecycle_confirmation(
    authority: CentralPositionAuthority,
    evaluator: CentralReconciliationEvaluator,
) -> None:
    session_holder: dict = _long_base(state_revision=1, live_setup_id=_LIVE, trade_generation=_TG)
    tmp = Path(tempfile.mkdtemp(prefix="hlm-sm-int-stale-"))
    port = IsolatedAccountingPersistencePort(root=tmp)
    scope1 = AccountingPersistenceScope(
        symbol=_SYM,
        hedge_setup_id=_SETUP,
        live_setup_id=_LIVE,
        trade_generation=_TG,
    )
    stale_doc = replace(
        port.build_document(scope1, [], dedupe=DurableExecutionIdStore()),
        trade_generation=99,
    )
    port.save(scope1, stale_doc)

    async def _run() -> None:
        from tests.hlm_v2.test_position_authority_ws_rest_integration import _fake_positions
        from tests.hlm_v2.test_reconciliation_isolated_private_ws_worker_integration import (
            _SeqTransport,
            _noop_sleep,
        )

        inner = _fake_positions("500", "250")
        transport = _SeqTransport(inner, open_orders_seq=[_open_orders_for_idx(2)])
        harness = IsolatedPrivateWsRestWorkerHarness(
            transport=transport,  # type: ignore[arg-type]
            symbols=(_SYM,),
            primary_side="long",
            enabled=True,
            async_sleep=_noop_sleep,
            live_setup_id=_LIVE,
            trade_generation=_TG,
            position_authority=authority,
            reconciliation_evaluator=evaluator,
            reconciliation_plan=lambda _ev: ReconciliationIntegrationPlan(order_keys=(_key(idx=2),)),
            central_state_composer=IntegratedCentralStateComposer(),
            integrated_state_context=lambda _ev: (copy.deepcopy(session_holder), 1),
            accounting_recovery_factory=lambda _ev: recover_accounting_from_port(port, scope1),
        )
        norm = normalize_private_ws_message(
            json.loads(_order_fill_ws_line(idx=2)),
            connection_instance_id=harness.connection_instance_id,
            connection_generation=1,
            active_connection_generation=1,
            received_at_mono=1.0,
            received_at_utc_iso="t",
        )
        await harness._confirmation_stack(1).deliver(notification_from_normalized(norm))
        assert harness.receipt.integrated_state_snapshots
        snap = harness.receipt.integrated_state_snapshots[-1]
        assert snap.lifecycle_confirmation_eligible is False
        assert snap.trading_authorization_eligible is False
        assert any("stale_trade_generation" in b for b in snap.evidence_blockers)

    asyncio.run(_run())