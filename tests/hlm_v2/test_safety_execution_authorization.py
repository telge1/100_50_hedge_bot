"""Phase 3a.3 central safety and execution authorization."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from hlm.core.direction import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE, profile_for_primary_side
from hlm.core.direction.models import PrimarySide
from hlm.execution import (
    CanonicalOrderOperationsTransport,
    CentralExecutionPort,
    CreateOrderRequest,
    ExecutionOutcomePhase,
    OperationIdentity,
    OrderType,
    build_primary_market_open,
)
from hlm.execution.models import AmendOrderRequest
from hlm.safety import (
    AUTH_AMBIGUOUS_BLOCKS_RESUBMIT,
    AUTH_CREDENTIAL_BINDING_MISMATCH,
    AUTH_EXCHANGE_EVIDENCE_REQUIRED,
    AUTH_SESSION_BINDING_REQUIRED,
    AUTH_SHORT_PRIMARY_BLOCKED,
    AuthorizationContext,
    CentralSafetyPolicy,
    CoordinatorAuthorizationSnapshot,
    ExecutionAuthorizationCredential,
    ExecutionSafetyRequest,
    ExecutionSessionBinding,
    evaluate_central_execution_safety,
    resubmit_rejection_for_prior_outcome,
)
from order_engine.operations_v1 import CentralOrderOperations

from research_charts.hlm_canonical_order_manager_v1 import load_canonical_order_manager_stub
from research_charts.hlm_order_ownership_v1 import order_belongs_to_setup


def _ctx(*, short: bool = False) -> AuthorizationContext:
    return AuthorizationContext(
        coordinator_trading_authorized=True,
        exchange_writes_allowed=True,
        real_execution_armed=True,
        short_primary_real_permitted=short,
    )


def _ident(setup: str = "setup-a", gen: int = 4) -> OperationIdentity:
    return OperationIdentity.new(setup_id=setup, trade_generation=gen, order_link_id="h:setupa:g4")


def _cred(
    profile,
    ident: OperationIdentity,
    *,
    kind: str,
    symbol: str,
    short: bool = False,
) -> ExecutionAuthorizationCredential:
    return ExecutionAuthorizationCredential.for_operation(
        _ctx(short=short),
        operation_id=ident.operation_id,
        correlation_id=ident.correlation_id,
        symbol=symbol,
        profile=profile,
        operation_kind=kind,
        setup_id=ident.setup_id or "",
        trade_generation=ident.trade_generation or 0,
    )


@dataclass
class CountingTransport:
    calls: int = 0

    def create_order(self, request: CreateOrderRequest):
        self.calls += 1
        from hlm.execution.models import ExecutionOutcomePhase, TransportExchangeResponse

        return TransportExchangeResponse(phase=ExecutionOutcomePhase.ACK_ACCEPTED, ret_code=0, dry_run=True)

    def amend_order(self, request: AmendOrderRequest):
        self.calls += 1
        from hlm.execution.models import ExecutionOutcomePhase, TransportExchangeResponse

        return TransportExchangeResponse(phase=ExecutionOutcomePhase.ACK_ACCEPTED, ret_code=0, dry_run=True)

    def cancel_order(self, request):
        self.calls += 1
        from hlm.execution.models import ExecutionOutcomePhase, TransportExchangeResponse

        return TransportExchangeResponse(phase=ExecutionOutcomePhase.ACK_ACCEPTED, ret_code=0, dry_run=True)


def test_missing_session_binding_rejects_zero_transport() -> None:
    transport = CountingTransport()
    port = CentralExecutionPort(transport, safety_policy=CentralSafetyPolicy(session_binding_required=True))
    ident = _ident()
    req = build_primary_market_open(
        LONG_PRIMARY_PROFILE,
        symbol="DOGEUSDT",
        qty="1",
        identity=ident,
        order_link_id=ident.order_link_id,
        exchange_evidence_confirmed=True,
    )
    cred = _cred(LONG_PRIMARY_PROFILE, ident, kind="create", symbol="DOGEUSDT")
    result = port.create_order(req, credential=cred)
    assert result.authorization_rejection == AUTH_SESSION_BINDING_REQUIRED
    assert transport.calls == 0


@pytest.mark.parametrize("side", [PrimarySide.LONG, PrimarySide.SHORT])
def test_mirrored_authorized_flow_with_session(side) -> None:
    transport = CountingTransport()
    session = ExecutionSessionBinding(active_setup_id="setup-a", active_trade_generation=4)
    port = CentralExecutionPort(
        transport,
        session=session,
        order_link_belongs_to_setup=order_belongs_to_setup,
        safety_policy=CentralSafetyPolicy(
            session_binding_required=True,
            ownership_check_required_when_link_present=False,
        ),
    )
    profile = profile_for_primary_side(side)
    ident = OperationIdentity.new(setup_id="setup-a", trade_generation=4, order_link_id=None)
    req = build_primary_market_open(
        profile,
        symbol="DOGEUSDT",
        qty="1",
        identity=ident,
        exchange_evidence_confirmed=True,
    )
    cred = _cred(profile, ident, kind="create", symbol="DOGEUSDT", short=side == PrimarySide.SHORT)
    result = port.create_order(req, credential=cred)
    assert transport.calls == 1
    assert result.dry_run


def test_short_primary_blocked_zero_transport() -> None:
    transport = CountingTransport()
    session = ExecutionSessionBinding(active_setup_id="setup-a", active_trade_generation=4)
    port = CentralExecutionPort(
        transport,
        session=session,
        order_link_belongs_to_setup=order_belongs_to_setup,
    )
    ident = _ident()
    req = build_primary_market_open(
        SHORT_PRIMARY_PROFILE,
        symbol="X",
        qty="1",
        identity=ident,
        exchange_evidence_confirmed=True,
    )
    cred = _cred(SHORT_PRIMARY_PROFILE, ident, kind="create", symbol="X", short=False)
    result = port.create_order(req, credential=cred)
    assert result.authorization_rejection == AUTH_SHORT_PRIMARY_BLOCKED
    assert transport.calls == 0


def test_credential_binding_mismatch() -> None:
    ident = _ident()
    req = ExecutionSafetyRequest(
        operation_kind="create",
        symbol="DOGEUSDT",
        profile=LONG_PRIMARY_PROFILE,
        operation_id=ident.operation_id,
        correlation_id=ident.correlation_id,
        setup_id=ident.setup_id,
        trade_generation=ident.trade_generation,
        order_link_id=ident.order_link_id,
        exchange_evidence_confirmed=True,
    )
    wrong = _cred(LONG_PRIMARY_PROFILE, ident, kind="amend", symbol="DOGEUSDT")
    err = evaluate_central_execution_safety(
        req,
        wrong,
        policy=CentralSafetyPolicy(session_binding_required=False),
        session=None,
    )
    assert err == AUTH_CREDENTIAL_BINDING_MISMATCH


def test_exchange_evidence_required_for_risk_increasing() -> None:
    ident = _ident()
    req = ExecutionSafetyRequest(
        operation_kind="create",
        symbol="X",
        profile=LONG_PRIMARY_PROFILE,
        operation_id=ident.operation_id,
        correlation_id=ident.correlation_id,
        setup_id=ident.setup_id,
        trade_generation=ident.trade_generation,
        order_link_id=None,
        exchange_evidence_confirmed=False,
    )
    cred = _cred(LONG_PRIMARY_PROFILE, ident, kind="create", symbol="X")
    err = evaluate_central_execution_safety(
        req,
        cred,
        policy=CentralSafetyPolicy(session_binding_required=False),
        session=None,
    )
    assert err == AUTH_EXCHANGE_EVIDENCE_REQUIRED


def test_coordinator_denial() -> None:
    ident = _ident()
    req = ExecutionSafetyRequest(
        operation_kind="cancel",
        symbol="X",
        profile=LONG_PRIMARY_PROFILE,
        operation_id=ident.operation_id,
        correlation_id=ident.correlation_id,
        setup_id=ident.setup_id,
        trade_generation=ident.trade_generation,
        order_link_id=None,
        coordinator=CoordinatorAuthorizationSnapshot(authorized=False, reason="coordinator_action_not_allowed"),
    )
    cred = _cred(LONG_PRIMARY_PROFILE, ident, kind="cancel", symbol="X")
    err = evaluate_central_execution_safety(
        req,
        cred,
        policy=CentralSafetyPolicy(session_binding_required=False, exchange_evidence_required_for_risk_increasing=False),
        session=None,
    )
    assert err == "coordinator_action_not_allowed"


def test_ambiguous_outcome_blocks_resubmit() -> None:
    assert resubmit_rejection_for_prior_outcome(
        ExecutionOutcomePhase.ACK_AMBIGUOUS.value,
        exchange_acknowledged=False,
    ) == AUTH_AMBIGUOUS_BLOCKS_RESUBMIT