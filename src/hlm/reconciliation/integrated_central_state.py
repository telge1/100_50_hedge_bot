"""Isolated harness: PA + reconciliation + accounting → revision-bound central state snapshot."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from hlm.accounting import AccountingState
from hlm.core.direction.profile import DirectionProfile, profile_for_side
from hlm.core.models.session import TradingSessionView
from hlm.core.models.trading_state_view import CentralTradingStateView
from hlm.core.state_machine import (
    AccountingDerivationInput,
    CentralStateDerivationEvaluator,
    CentralStateDerivationOutcome,
    PositionAuthorityDerivationInput,
    ReconciliationDerivationInput,
    StateDerivationRequest,
)
from hlm.core.state_machine.evidence_guards import collect_evidence_blockers, lifecycle_confirmation_eligible
from hlm.observability import ComponentId, log_decision
from hlm.persistence.recovery import AccountingRecoveryResult
from hlm.persistence.scope import AccountingPersistenceScope

from .evidence_models import CentralReconciliationEvidence
from .position_authority_bridge import IsolatedPositionConsumerView


@dataclass(frozen=True, slots=True)
class IntegratedCentralStateScope:
    symbol: str
    live_setup_id: str
    trade_generation: int | str
    account_scope: str
    primary_side: str
    state_revision: int
    correlation_id: str


@dataclass(frozen=True, slots=True)
class IntegratedCentralStateSnapshot:
    """
    Immutable central state for isolated consumers (future Trading Manager).

    ``trading_authorization_eligible`` is always False here — derivation never authorizes writes.
    ``lifecycle_confirmation_eligible`` defers confirmed lifecycle advancement only; it is not trading auth.
    """

    scope: IntegratedCentralStateScope
    main_state: str
    snapshot_schema: str
    order_substates: Mapping[str, Any]
    flat_evidence: Mapping[str, Any]
    derivation_reasons: tuple[str, ...]
    lifecycle_confirmation_eligible: bool
    trading_authorization_eligible: bool
    evidence_blockers: tuple[str, ...]
    scope_alignment_blockers: tuple[str, ...]
    position_observation_revision: float | None
    ledger_revision: str | None
    connection_generation: int | None
    fees_paid: str | None
    outcome: CentralStateDerivationOutcome

    @property
    def lifecycle_advancement_confirmed(self) -> bool:
        return self.lifecycle_confirmation_eligible

    def to_trading_state_view(self) -> CentralTradingStateView:
        return trading_state_view_from_integrated(self)


def trading_state_view_from_integrated(snap: IntegratedCentralStateSnapshot) -> CentralTradingStateView:
    return CentralTradingStateView(
        symbol=snap.scope.symbol,
        live_setup_id=snap.scope.live_setup_id,
        trade_generation=snap.scope.trade_generation,
        primary_side=snap.scope.primary_side,
        main_state=snap.main_state,
        state_revision=int(snap.scope.state_revision),
        correlation_id=str(snap.scope.correlation_id),
        lifecycle_confirmation_eligible=snap.lifecycle_confirmation_eligible,
        evidence_blockers=snap.evidence_blockers,
        scope_alignment_blockers=snap.scope_alignment_blockers,
    )


def _norm_symbol(raw: str | None) -> str:
    return str(raw or "").strip().upper()


def collect_scope_alignment_blockers(
    *,
    scope: IntegratedCentralStateScope,
    session: TradingSessionView,
    position_view: IsolatedPositionConsumerView | None,
    reconciliation: CentralReconciliationEvidence | None,
    accounting_scope: AccountingPersistenceScope | None,
) -> tuple[str, ...]:
    blockers: list[str] = []
    sess_sym = _norm_symbol(session.symbol())
    if sess_sym and sess_sym != _norm_symbol(scope.symbol):
        blockers.append("scope_session_symbol_mismatch")
    sess_setup = str(session.live_setup_id() or "")
    if sess_setup and sess_setup != scope.live_setup_id:
        blockers.append("scope_session_live_setup_mismatch")
    sess_tg = session.trade_generation()
    if sess_tg is not None and str(sess_tg) != str(scope.trade_generation):
        blockers.append("scope_session_trade_generation_mismatch")
    if position_view is not None:
        if _norm_symbol(position_view.symbol) != _norm_symbol(scope.symbol):
            blockers.append("scope_position_authority_symbol_mismatch")
        if str(position_view.live_setup_id) != scope.live_setup_id:
            blockers.append("scope_position_authority_live_setup_mismatch")
        if (
            position_view.trade_generation is not None
            and str(position_view.trade_generation) != str(scope.trade_generation)
        ):
            blockers.append("scope_position_authority_trade_generation_mismatch")
        if str(position_view.account_scope) != scope.account_scope:
            blockers.append("scope_position_authority_account_mismatch")
    if reconciliation is not None:
        rs = reconciliation.scope
        if _norm_symbol(rs.symbol) != _norm_symbol(scope.symbol):
            blockers.append("scope_reconciliation_symbol_mismatch")
        if str(rs.live_setup_id) != scope.live_setup_id:
            blockers.append("scope_reconciliation_live_setup_mismatch")
        if str(rs.trade_generation) != str(scope.trade_generation):
            blockers.append("scope_reconciliation_trade_generation_mismatch")
        if str(rs.account_scope) != scope.account_scope:
            blockers.append("scope_reconciliation_account_mismatch")
    if accounting_scope is not None:
        if accounting_scope.normalized_symbol() != _norm_symbol(scope.symbol):
            blockers.append("scope_accounting_symbol_mismatch")
        if str(accounting_scope.live_setup_id) != scope.live_setup_id:
            blockers.append("scope_accounting_live_setup_mismatch")
        if str(accounting_scope.trade_generation) != str(scope.trade_generation):
            blockers.append("scope_accounting_trade_generation_mismatch")
        if str(accounting_scope.account_scope) != scope.account_scope:
            blockers.append("scope_accounting_account_mismatch")
    return tuple(sorted(set(blockers)))


def overlay_session_from_position_view(
    session_doc: dict[str, Any],
    view: IsolatedPositionConsumerView,
) -> dict[str, Any]:
    doc = copy.deepcopy(session_doc)
    doc["symbol"] = view.symbol
    doc["live_setup_id"] = view.live_setup_id
    doc["trade_generation"] = view.trade_generation
    doc["primary_side"] = view.primary_side
    doc.setdefault("account_scope", view.account_scope)
    pa = copy.deepcopy(view.bundle)
    doc["position_authority"] = pa
    acct = dict(doc.get("accounting") or {})
    if view.long_qty is not None:
        acct["long_qty"] = view.long_qty
    if view.short_qty is not None:
        acct["short_qty"] = view.short_qty
    doc["accounting"] = acct
    return doc


def accounting_input_from_recovery(
    recovery: AccountingRecoveryResult | None,
    *,
    state: AccountingState | None = None,
) -> AccountingDerivationInput | None:
    if recovery is None and state is None:
        return None
    if recovery is not None:
        st = recovery.state if recovery.state is not None else state
        snap = st.to_dict() if st is not None else None
        return AccountingDerivationInput(
            snapshot=snap,
            recovery_ok=recovery.ok,
            recovery_blockers=recovery.blockers,
            ledger_revision=st.ledger_revision if st is not None else None,
        )
    assert state is not None
    return AccountingDerivationInput(
        snapshot=state.to_dict(),
        recovery_ok=True,
        recovery_blockers=(),
        ledger_revision=state.ledger_revision,
    )


def reconciliation_input_from_evidence(
    evidence: CentralReconciliationEvidence | None,
) -> ReconciliationDerivationInput | None:
    if evidence is None:
        return None
    return ReconciliationDerivationInput(
        rest_complete=evidence.rest_complete,
        blockers=evidence.blockers,
        trade_generation=evidence.scope.trade_generation,
    )


def position_input_from_view(view: IsolatedPositionConsumerView | None) -> PositionAuthorityDerivationInput | None:
    if view is None:
        return None
    return PositionAuthorityDerivationInput(
        bundle=copy.deepcopy(view.bundle),
        freshness=view.freshness,
        trade_generation=view.trade_generation,
    )


@dataclass(frozen=True, slots=True)
class IntegratedCentralStateComposeRequest:
    scope: IntegratedCentralStateScope
    session_doc: dict[str, Any]
    open_orders: list[dict[str, Any]] | None = None
    position_view: IsolatedPositionConsumerView | None = None
    reconciliation_evidence: CentralReconciliationEvidence | None = None
    accounting_recovery: AccountingRecoveryResult | None = None
    accounting_state: AccountingState | None = None
    accounting_scope: AccountingPersistenceScope | None = None
    connection_generation: int | None = None
    direction_profile: DirectionProfile | None = None


def compose_integrated_central_state(
    request: IntegratedCentralStateComposeRequest,
    *,
    evaluator: CentralStateDerivationEvaluator | None = None,
) -> IntegratedCentralStateSnapshot:
    return IntegratedCentralStateComposer(evaluator).compose(request)


class IntegratedCentralStateComposer:
    """Wires confirmed evidence into ``CentralStateDerivationEvaluator`` (read-only)."""

    def __init__(self, evaluator: CentralStateDerivationEvaluator | None = None) -> None:
        self._evaluator = evaluator or CentralStateDerivationEvaluator()

    def compose(self, request: IntegratedCentralStateComposeRequest) -> IntegratedCentralStateSnapshot:
        profile = request.direction_profile or profile_for_side(request.scope.primary_side)
        doc = copy.deepcopy(request.session_doc)
        if request.position_view is not None:
            doc = overlay_session_from_position_view(doc, request.position_view)
        doc["primary_side"] = profile.primary_position_side
        doc["symbol"] = request.scope.symbol
        doc["live_setup_id"] = request.scope.live_setup_id
        doc["trade_generation"] = request.scope.trade_generation
        doc["state_revision"] = int(request.scope.state_revision)

        session = TradingSessionView.from_mapping(doc)
        scope_blockers = collect_scope_alignment_blockers(
            scope=request.scope,
            session=session,
            position_view=request.position_view,
            reconciliation=request.reconciliation_evidence,
            accounting_scope=request.accounting_scope,
        )
        derivation_request = StateDerivationRequest(
            session=session,
            open_orders=request.open_orders,
            position_authority=position_input_from_view(request.position_view),
            reconciliation=reconciliation_input_from_evidence(request.reconciliation_evidence),
            accounting=accounting_input_from_recovery(
                request.accounting_recovery,
                state=request.accounting_state,
            ),
            state_revision=request.scope.state_revision,
            correlation_id=request.scope.correlation_id,
        )
        outcome = self._evaluator.derive(derivation_request)
        evidence_blockers = collect_evidence_blockers(derivation_request)
        merged_blockers = tuple(sorted(set(evidence_blockers + scope_blockers)))
        eligible = lifecycle_confirmation_eligible(
            main_state=outcome.snapshot.main_state,
            evidence_blockers=merged_blockers,
        )
        fees_paid: str | None = None
        acct_in = derivation_request.accounting
        if acct_in is not None and acct_in.snapshot is not None:
            fees_paid = str(acct_in.snapshot.get("fees_paid") or "")
        pos_rev = None
        if request.position_view is not None:
            pos_rev = request.position_view.observation_revision
        ledger_rev = acct_in.ledger_revision if acct_in is not None else None

        log_decision(
            ComponentId.STATE_MACHINE,
            event_name="integrated_central_state_composed",
            message="Integrated central state snapshot composed",
            decision="eligible" if eligible else "deferred",
            inputs={
                "main_state": outcome.snapshot.main_state,
                "correlation_id": request.scope.correlation_id,
                "trade_generation": request.scope.trade_generation,
                "scope_blockers": list(scope_blockers),
            },
            result={
                "lifecycle_confirmation_eligible": eligible,
                "trading_authorization_eligible": False,
                "evidence_blockers": list(merged_blockers),
            },
        )
        return IntegratedCentralStateSnapshot(
            scope=request.scope,
            main_state=outcome.snapshot.main_state,
            snapshot_schema=outcome.snapshot.schema,
            order_substates=dict(outcome.snapshot.order_substates),
            flat_evidence=dict(outcome.snapshot.flat_evidence),
            derivation_reasons=outcome.snapshot.derivation_reasons,
            lifecycle_confirmation_eligible=eligible,
            trading_authorization_eligible=False,
            evidence_blockers=merged_blockers,
            scope_alignment_blockers=scope_blockers,
            position_observation_revision=pos_rev,
            ledger_revision=ledger_rev,
            connection_generation=request.connection_generation,
            fees_paid=fees_paid,
            outcome=outcome,
        )