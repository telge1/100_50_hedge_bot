"""Phase 3a.4 execution safety finalization — dedup, fingerprints, order-id ownership."""

from __future__ import annotations

import threading
from dataclasses import dataclass

import pytest

from hlm.core.direction import LONG_PRIMARY_PROFILE
from hlm.execution import (
    CentralExecutionPort,
    ExecutionOutcomePhase,
    OperationIdentity,
    build_cancel,
    build_primary_market_open,
    build_rehedge_trigger_amend,
)
from hlm.execution.submission_guard import InFlightOperationGuard
from hlm.safety import (
    AUTH_CREDENTIAL_BINDING_MISMATCH,
    AUTH_FOREIGN_ORDER_ID,
    AUTH_OWNERSHIP_CHECK_REQUIRED,
    AUTH_STALE_AUTHORIZATION_SNAPSHOT,
    AuthorizationContext,
    CentralSafetyPolicy,
    DUPLICATE_OPERATION_SUBMISSION,
    ExecutionSessionBinding,
    evaluate_central_execution_safety,
)
from hlm.safety.request_builders import safety_request_from_amend, safety_request_from_create

from tests.hlm_v2.execution_cred_helper import credential_for_amend, credential_for_cancel, credential_for_create


def _ctx(*, gen: int = 3) -> AuthorizationContext:
    return AuthorizationContext(
        coordinator_trading_authorized=True,
        exchange_writes_allowed=True,
        real_execution_armed=True,
        authorized_trade_generation=gen,
    )


class SeqTransport:
    calls: int = 0

    def create_order(self, request):
        self.calls += 1
        from hlm.execution.models import TransportExchangeResponse

        return TransportExchangeResponse(phase=ExecutionOutcomePhase.ACK_ACCEPTED, ret_code=0, dry_run=True)

    def amend_order(self, request):
        return self.create_order(request)

    def cancel_order(self, request):
        return self.create_order(request)

    def set_trading_stop(self, request):
        return self.create_order(request)


def test_duplicate_credential_second_submit_zero_transport() -> None:
    transport = SeqTransport()
    guard = InFlightOperationGuard()
    port = CentralExecutionPort(
        transport,
        session=ExecutionSessionBinding(active_setup_id="s1", active_trade_generation=3),
        safety_policy=CentralSafetyPolicy(
            session_binding_required=True,
            ownership_check_required_when_link_present=False,
            ownership_by_order_id_for_amend_cancel=False,
        ),
        submission_guard=guard,
    )
    ident = OperationIdentity.new(setup_id="s1", trade_generation=3)
    req = build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="1", identity=ident, exchange_evidence_confirmed=True)
    cred = credential_for_create(_ctx(gen=3), req)
    first = port.create_order(req, credential=cred)
    assert first.dry_run
    assert transport.calls == 1
    second = port.create_order(req, credential=cred)
    assert second.authorization_rejection == DUPLICATE_OPERATION_SUBMISSION
    assert transport.calls == 1


def test_changed_qty_fingerprint_mismatch() -> None:
    ident = OperationIdentity.new(setup_id="s1", trade_generation=3)
    req1 = build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="1", identity=ident, exchange_evidence_confirmed=True)
    cred = credential_for_create(_ctx(gen=3), req1)
    req2 = build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="2", identity=ident, exchange_evidence_confirmed=True)
    err = evaluate_central_execution_safety(
        safety_request_from_create(req2),
        cred,
        policy=CentralSafetyPolicy(session_binding_required=False),
        session=None,
    )
    assert err == AUTH_CREDENTIAL_BINDING_MISMATCH


def test_concurrent_same_operation_single_transport() -> None:
    transport = SeqTransport()
    guard = InFlightOperationGuard()
    port = CentralExecutionPort(
        transport,
        session=ExecutionSessionBinding(active_setup_id="s1", active_trade_generation=3),
        safety_policy=CentralSafetyPolicy(
            ownership_check_required_when_link_present=False,
            ownership_by_order_id_for_amend_cancel=False,
        ),
        submission_guard=guard,
    )
    ident = OperationIdentity.new(setup_id="s1", trade_generation=3)
    req = build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="1", identity=ident, exchange_evidence_confirmed=True)
    cred = credential_for_create(_ctx(gen=3), req)
    results: list = []

    def worker() -> None:
        results.append(port.create_order(req, credential=cred))

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert transport.calls == 1
    assert sum(1 for r in results if r.authorization_rejection == DUPLICATE_OPERATION_SUBMISSION) == 1


def test_amend_without_link_requires_order_id_ownership() -> None:
    ident = OperationIdentity.new(setup_id="s1", trade_generation=3)
    amend_req = build_rehedge_trigger_amend(
        LONG_PRIMARY_PROFILE, symbol="X", order_id="foreign-oid", trigger_price="0.1", identity=ident
    )
    err = evaluate_central_execution_safety(
        safety_request_from_amend(amend_req),
        credential_for_amend(_ctx(gen=3), amend_req),
        policy=CentralSafetyPolicy(session_binding_required=False, ownership_by_order_id_for_amend_cancel=True),
        session=None,
        order_id_belongs_to_setup=lambda _s, oid: oid == "owned-oid",
    )
    assert err == AUTH_FOREIGN_ORDER_ID


def test_amend_without_link_missing_registry_fail_closed() -> None:
    ident = OperationIdentity.new(setup_id="s1", trade_generation=3)
    amend_req = build_rehedge_trigger_amend(
        LONG_PRIMARY_PROFILE, symbol="X", order_id="any", trigger_price="0.1", identity=ident
    )
    err = evaluate_central_execution_safety(
        safety_request_from_amend(amend_req),
        credential_for_amend(_ctx(gen=3), amend_req),
        policy=CentralSafetyPolicy(session_binding_required=False),
        session=None,
        order_id_belongs_to_setup=None,
    )
    assert err == AUTH_OWNERSHIP_CHECK_REQUIRED


def test_stale_authorization_snapshot_generation() -> None:
    ident = OperationIdentity.new(setup_id="s1", trade_generation=5)
    req = build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="1", identity=ident, exchange_evidence_confirmed=True)
    err = evaluate_central_execution_safety(
        safety_request_from_create(req),
        credential_for_create(_ctx(gen=3), req),
        policy=CentralSafetyPolicy(session_binding_required=False, exchange_evidence_required_for_risk_increasing=False),
        session=None,
    )
    assert err == AUTH_STALE_AUTHORIZATION_SNAPSHOT


def test_risk_reducing_cancel_skips_exchange_evidence() -> None:
    profile = LONG_PRIMARY_PROFILE
    ident = OperationIdentity.new(setup_id="s1", trade_generation=3)
    cancel_req = build_cancel(profile, symbol="X", order_id="owned-oid", identity=ident)
    from hlm.safety.request_builders import safety_request_from_cancel

    err = evaluate_central_execution_safety(
        safety_request_from_cancel(cancel_req),
        credential_for_cancel(_ctx(gen=3), cancel_req),
        policy=CentralSafetyPolicy(
            session_binding_required=False,
            exchange_evidence_required_for_risk_increasing=True,
            ownership_by_order_id_for_amend_cancel=False,
        ),
        session=None,
    )
    assert err is None