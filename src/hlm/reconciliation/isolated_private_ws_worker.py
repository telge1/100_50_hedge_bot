"""Read-only isolated worker bridge — private WS + REST confirmation (default OFF)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Mapping

from hlm.core.direction.profile import DirectionProfile, profile_for_side
from hlm.core.models.session import TradingSessionView

if TYPE_CHECKING:
    from hlm.execution.integrated_trading_pipeline import IntegratedTradingExecutionOutcome, IntegratedTradingExecutionPipeline
from hlm.exchange.bybit.rest.snapshot_recovery_port import SnapshotComposeRestRecoveryPort
from hlm.exchange.bybit.rest.transport import ReadonlyBybitRestTransport
from hlm.exchange.bybit.websocket.private import (
    PrivateWebSocketLifecycle,
    PrivateWsReconnectOrchestrator,
    ReconnectBackoffConfig,
    V2_HLM_SUBSCRIPTION_TOPICS,
)
from hlm.observability import ComponentId, log_decision
from hlm.positions import CentralPositionAuthority, EvidenceScope

from .evaluate import CentralReconciliationEvaluator
from .integrated_reconcile_bridge import (
    IntegratedReconciliationOutcome,
    ReconciliationIntegrationPlan,
    integrate_central_reconciliation_after_evidence,
    reconciliation_scope_from_harness,
)
from .position_authority_bridge import (
    IsolatedPositionConsumerView,
    PositionAuthorityIngestResult,
    find_compose_snapshot_for_evidence,
    ingest_ws_rest_confirmation_evidence,
)
from .integrated_central_state import (
    IntegratedCentralStateComposeRequest,
    IntegratedCentralStateComposer,
    IntegratedCentralStateScope,
    IntegratedCentralStateSnapshot,
)
from .ws_rest_confirmation import (
    WsRestConfirmationCoordinator,
    WsRestConfirmationEvidence,
    WsRestConfirmationNotificationPort,
    WsRestConfirmationPolicy,
    WsRestConfirmationSession,
    WsRestConfirmationStatus,
)

AsyncSleep = Callable[[float], Awaitable[None]]
TransportFactory = Callable[[], Any]
AuthSignerFactory = Callable[[], Any]
ReconciliationPlanFactory = Callable[[WsRestConfirmationEvidence], ReconciliationIntegrationPlan | None]
IntegratedStateContextFactory = Callable[
    [WsRestConfirmationEvidence],
    tuple[dict[str, Any], int] | None,
]
AccountingRecoveryFactory = Callable[[WsRestConfirmationEvidence], Any | None]


def isolated_private_ws_worker_enabled() -> bool:
    """Opt-in gate — production worker remains on legacy path by default."""
    return os.environ.get("HLM_V2_ISOLATED_PRIVATE_WS_WORKER", "").strip().lower() in {"1", "true", "yes"}


@dataclass
class IsolatedPrivateWsRestWorkerReceipt:
    evidence: list[WsRestConfirmationEvidence] = field(default_factory=list)
    position_ingests: list[PositionAuthorityIngestResult] = field(default_factory=list)
    consumer_snapshots: list[IsolatedPositionConsumerView] = field(default_factory=list)
    notifications_delivered: int = 0
    rest_recovery_calls: int = 0
    rest_compose_calls: int = 0
    reconciliation_outcomes: list[IntegratedReconciliationOutcome] = field(default_factory=list)
    supplemental_order_history_reads: int = 0
    supplemental_execution_history_reads: int = 0
    integrated_state_snapshots: list[IntegratedCentralStateSnapshot] = field(default_factory=list)
    trading_execution_outcomes: list[Any] = field(default_factory=list)


@dataclass
class IsolatedPrivateWsRestWorkerHarness:
    """Wires orchestrator → confirmation port → snapshot REST recovery (read-only)."""

    transport: ReadonlyBybitRestTransport
    symbols: tuple[str, ...]
    primary_side: str
    connection_instance_id: str = "isolated-pv2-worker"
    enabled: bool = False
    policy: WsRestConfirmationPolicy = field(default_factory=WsRestConfirmationPolicy)
    async_sleep: AsyncSleep | None = None
    live_setup_id: str = "isolated-hlm-live"
    trade_generation: int | str = 1
    account_scope: str = "default"
    position_authority: CentralPositionAuthority | None = None
    reconciliation_evaluator: CentralReconciliationEvaluator | None = None
    reconciliation_plan: ReconciliationPlanFactory | None = None
    direction_profile: DirectionProfile | None = None
    central_state_composer: IntegratedCentralStateComposer | None = None
    integrated_state_context: IntegratedStateContextFactory | None = None
    accounting_recovery_factory: AccountingRecoveryFactory | None = None
    trading_execution_pipeline: Any | None = None
    trading_preview: Mapping[str, Any] | None = None
    receipt: IsolatedPrivateWsRestWorkerReceipt = field(default_factory=IsolatedPrivateWsRestWorkerReceipt)
    _orchestrator: PrivateWsReconnectOrchestrator | None = field(default=None, init=False)
    _recovery_port: SnapshotComposeRestRecoveryPort | None = field(default=None, init=False)
    _generation: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        if not self.enabled:
            self.enabled = isolated_private_ws_worker_enabled()
        if self.central_state_composer is None:
            self.central_state_composer = IntegratedCentralStateComposer()
        self._recovery_port = SnapshotComposeRestRecoveryPort(transport=self.transport)

    def _build_orchestrator(self) -> PrivateWsReconnectOrchestrator:
        sleep = self.async_sleep
        life = PrivateWebSocketLifecycle(async_sleep=sleep)
        return PrivateWsReconnectOrchestrator(
            lifecycle=life,
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.01, max_delay_sec=0.05),
            heartbeat_interval_sec=3600.0,
            async_sleep=sleep,
        )

    def _confirmation_stack(self, generation: int) -> WsRestConfirmationNotificationPort:
        assert self._recovery_port is not None
        session = WsRestConfirmationSession(
            connection_instance_id=self.connection_instance_id,
            active_connection_generation=generation,
            primary_side=self.primary_side,
            default_symbols=self.symbols,
        )
        coord = WsRestConfirmationCoordinator(
            recovery_port=self._recovery_port,
            session=session,
            policy=self.policy,
            async_sleep=self.async_sleep,
        )
        async def _after_evidence(ev: WsRestConfirmationEvidence) -> None:
            await self._maybe_ingest_position_authority(ev, connection_generation=generation)
            await self._maybe_integrate_central_reconciliation(ev, connection_generation=generation)
            self._maybe_compose_integrated_central_state(ev, connection_generation=generation)

        return WsRestConfirmationNotificationPort(
            coordinator=coord,
            evidence_sink=self.receipt.evidence,
            after_evidence=_after_evidence,
        )

    def evidence_scope(self, *, symbol: str) -> EvidenceScope:
        return EvidenceScope(
            symbol=symbol,
            live_setup_id=self.live_setup_id,
            trade_generation=self.trade_generation,
            account_scope=self.account_scope,
        )

    async def _maybe_ingest_position_authority(
        self,
        evidence: WsRestConfirmationEvidence,
        *,
        connection_generation: int,
    ) -> None:
        if self.position_authority is None or not self.symbols:
            return
        sym = self.symbols[0]
        scope = self.evidence_scope(symbol=sym)
        assert self._recovery_port is not None
        result = ingest_ws_rest_confirmation_evidence(
            authority=self.position_authority,
            scope=scope,
            evidence=evidence,
            recovery_port=self._recovery_port,
            active_connection_generation=connection_generation,
            primary_side=self.primary_side,
        )
        self.receipt.position_ingests.append(result)
        if result.consumer_view is not None:
            self.receipt.consumer_snapshots.append(result.consumer_view)

    def reconciliation_scope(self, *, symbol: str):
        return reconciliation_scope_from_harness(
            symbol=symbol,
            live_setup_id=self.live_setup_id,
            trade_generation=self.trade_generation,
            account_scope=self.account_scope,
        )

    async def _maybe_integrate_central_reconciliation(
        self,
        evidence: WsRestConfirmationEvidence,
        *,
        connection_generation: int,
    ) -> None:
        if self.reconciliation_evaluator is None or self.reconciliation_plan is None or not self.symbols:
            return
        plan = self.reconciliation_plan(evidence)
        if plan is None:
            return
        sym = self.symbols[0]
        scope = self.reconciliation_scope(symbol=sym)
        profile = self.direction_profile or profile_for_side(self.primary_side)
        position_bundle = None
        view = self.latest_consumer_snapshot(symbol=sym)
        if view is not None:
            position_bundle = {
                "source": "isolated_position_consumer",
                "long_state": view.long_state,
                "short_state": view.short_state,
                "freshness": view.freshness,
            }
        assert self._recovery_port is not None
        outcome = await integrate_central_reconciliation_after_evidence(
            evidence=evidence,
            recovery_port=self._recovery_port,
            transport=self.transport,
            scope=scope,
            profile=profile,
            evaluator=self.reconciliation_evaluator,
            plan=plan,
            active_connection_generation=connection_generation,
            expected_trade_generation=self.trade_generation,
            position_bundle=position_bundle,
        )
        self.receipt.reconciliation_outcomes.append(outcome)
        self.receipt.supplemental_order_history_reads += outcome.supplemental_reads.order_history
        self.receipt.supplemental_execution_history_reads += outcome.supplemental_reads.execution_history

    def _confirmed_open_orders_for_state_machine(
        self,
        evidence: WsRestConfirmationEvidence,
    ) -> list[dict[str, Any]] | None:
        """Confirmed REST open-order rows for SM derive; None when not confirmed."""
        if evidence.status != WsRestConfirmationStatus.CONFIRMED or self._recovery_port is None:
            return None
        snap = find_compose_snapshot_for_evidence(self._recovery_port, evidence)
        if snap is None or snap.open_orders is None or not snap.open_orders.ok:
            return None
        return [order.to_legacy_dict() for order in snap.open_orders.orders]

    def _maybe_compose_integrated_central_state(
        self,
        evidence: WsRestConfirmationEvidence,
        *,
        connection_generation: int,
    ) -> None:
        if self.integrated_state_context is None or not self.symbols:
            return
        ctx = self.integrated_state_context(evidence)
        if ctx is None:
            return
        session_doc, state_revision = ctx
        composer = self.central_state_composer
        if composer is None:
            return
        sym = self.symbols[0]
        corr = evidence.confirmation_correlation_id or evidence.notification_correlation_id
        scope = IntegratedCentralStateScope(
            symbol=sym,
            live_setup_id=self.live_setup_id,
            trade_generation=self.trade_generation,
            account_scope=self.account_scope,
            primary_side=self.primary_side,
            state_revision=int(state_revision),
            correlation_id=str(corr),
        )
        recon_ev = None
        if self.receipt.reconciliation_outcomes:
            last = self.receipt.reconciliation_outcomes[-1]
            if not last.skipped:
                recon_ev = last.evidence
        recovery = None
        if self.accounting_recovery_factory is not None:
            recovery = self.accounting_recovery_factory(evidence)
        snap = composer.compose(
            IntegratedCentralStateComposeRequest(
                scope=scope,
                session_doc=session_doc,
                open_orders=self._confirmed_open_orders_for_state_machine(evidence),
                position_view=self.latest_consumer_snapshot(symbol=sym),
                reconciliation_evidence=recon_ev,
                accounting_recovery=recovery,
                connection_generation=connection_generation,
                direction_profile=self.direction_profile,
            )
        )
        self.receipt.integrated_state_snapshots.append(snap)
        self._maybe_run_trading_execution_pipeline(session_doc=session_doc, snapshot=snap)

    def _maybe_run_trading_execution_pipeline(
        self,
        *,
        session_doc: dict[str, Any],
        snapshot: IntegratedCentralStateSnapshot,
    ) -> None:
        pipe = self.trading_execution_pipeline
        if pipe is None:
            return
        from hlm.execution.integrated_trading_pipeline import IntegratedTradingExecutionPipeline

        if not isinstance(pipe, IntegratedTradingExecutionPipeline):
            return
        profile = self.direction_profile or profile_for_side(self.primary_side)
        view = snapshot.to_trading_state_view()
        if not view.decision_evidence_ready:
            return
        outcome = pipe.run_tick(
            state_view=view,
            session=TradingSessionView.from_mapping(session_doc),
            profile=profile,
            preview=self.trading_preview,
        )
        self.receipt.trading_execution_outcomes.append(outcome)
        pipe.prior_executed_operation_keys = outcome.executed_operation_keys

    def latest_consumer_snapshot(self, *, symbol: str | None = None) -> IsolatedPositionConsumerView | None:
        sym = (symbol or (self.symbols[0] if self.symbols else "")).upper()
        for view in reversed(self.receipt.consumer_snapshots):
            if view.symbol == sym:
                return view
        return None

    async def run_until_disconnect(
        self,
        *,
        transport_factory: TransportFactory,
        auth_signer: Any,
        continuous_after_recovery: bool = True,
    ) -> None:
        if not self.enabled:
            log_decision(
                ComponentId.RECONCILIATION,
                event_name="isolated_private_ws_worker_skipped",
                message="isolated worker bridge disabled",
                decision="skip",
                inputs={"reason": "HLM_V2_ISOLATED_PRIVATE_WS_WORKER not enabled"},
            )
            return
        assert self._recovery_port is not None
        self._orchestrator = self._build_orchestrator()
        self._generation += 1
        gen = self._generation
        port = self._confirmation_stack(gen)
        self._orchestrator._notification_port = port  # noqa: SLF001 — isolated harness wiring
        await self._orchestrator.run_reconnect_loop(
            transport_factory=transport_factory,
            auth_signer=auth_signer,
            recovery_port=self._recovery_port,
            symbols=self.symbols,
            topics=V2_HLM_SUBSCRIPTION_TOPICS,
            continuous_after_recovery=continuous_after_recovery,
        )
        self.receipt.notifications_delivered = len(self.receipt.evidence)
        self.receipt.rest_recovery_calls = len(self._recovery_port.calls)
        self.receipt.rest_compose_calls = sum(r.compose_call_count for r in self._recovery_port.calls)

    async def shutdown(self) -> None:
        if self._orchestrator is not None:
            await self._orchestrator.shutdown()