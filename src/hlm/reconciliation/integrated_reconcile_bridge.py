"""WS REST confirmation + targeted REST history → CentralReconciliationEvaluator (harness only)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal

from hlm.core.direction.profile import DirectionProfile
from hlm.exchange.bybit.rest.models import (
    ExchangeReadOutcome,
    ExecutionHistoryReadResult,
    HistoricalOrderSnapshot,
    OpenOrdersReadResult,
    OrderHistoryReadResult,
)
from hlm.exchange.bybit.rest.port import BybitRestSnapshotPort, HistoryQueryScope
from hlm.exchange.bybit.rest.snapshot_recovery_port import SnapshotComposeRestRecoveryPort
from hlm.exchange.bybit.rest.auth import PrivateReadAuthProbe
from hlm.exchange.bybit.rest.models import PrivateAuthOutcome, PrivateReadAuthStatus
from hlm.observability import ComponentId, log_decision

from .contracts import OrderCorrelationKey, ReconciliationScope
from .evaluate import CentralReconciliationEvaluator, CentralReconciliationRequest
from .evidence_models import CentralReconciliationEvidence, OperationAmbiguityEvidence
from .order_state import find_open_order
from .position_authority_bridge import find_compose_snapshot_for_evidence
from .ws_rest_confirmation import WsRestConfirmationEvidence, WsRestConfirmationStatus


@dataclass(frozen=True, slots=True)
class _HarnessAuthProbe(PrivateReadAuthProbe):
    def probe(self) -> PrivateReadAuthStatus:
        return PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
            order_execution_disabled=True,
        )


@dataclass(frozen=True, slots=True)
class ReconciliationIntegrationPlan:
    """Per-notification reconciliation targets — supplemental history only when listed."""

    order_keys: tuple[OrderCorrelationKey, ...]
    order_history_keys: frozenset[OrderCorrelationKey] = frozenset()
    execution_history_keys: frozenset[OrderCorrelationKey] = frozenset()
    operation_ambiguities: tuple[OperationAmbiguityEvidence, ...] = ()
    acknowledged_orders: frozenset[str] = frozenset()
    max_order_history_pages: int | None = None
    max_execution_history_pages: int | None = None


@dataclass(frozen=True, slots=True)
class SupplementalRestReadCounts:
    order_history: int = 0
    execution_history: int = 0


@dataclass(frozen=True, slots=True)
class IntegratedReconciliationOutcome:
    evidence: CentralReconciliationEvidence
    supplemental_reads: SupplementalRestReadCounts
    skipped: bool = False
    skip_reason: str | None = None


def reconciliation_scope_from_harness(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str,
    account_scope: str,
) -> ReconciliationScope:
    return ReconciliationScope(
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        account_scope=account_scope,
    )


def _merge_order_history(results: list[OrderHistoryReadResult]) -> OrderHistoryReadResult | None:
    if not results:
        return None
    base = results[0]
    orders: list[HistoricalOrderSnapshot] = []
    raw_rows: list[dict] = []
    complete = True
    for res in results:
        if res.outcome != ExchangeReadOutcome.SUCCESS:
            complete = False
        if res.stats is not None and not res.stats.pagination_complete:
            complete = False
        if not res.snapshot_complete:
            complete = False
        orders.extend(res.orders)
        raw_rows.extend(res.raw_orders or tuple(o.to_legacy_row() for o in res.orders))
    return replace(
        base,
        orders=tuple(orders),
        raw_orders=tuple(raw_rows),
        snapshot_complete=complete and bool(base.snapshot_complete or orders),
    )


def _merge_execution_history(results: list[ExecutionHistoryReadResult]) -> ExecutionHistoryReadResult | None:
    if not results:
        return None
    base = results[0]
    executions = []
    complete = True
    conflict_total = 0
    for res in results:
        if res.outcome != ExchangeReadOutcome.SUCCESS:
            complete = False
        if res.stats is not None and not res.stats.pagination_complete:
            complete = False
        if not res.snapshot_complete:
            complete = False
        executions.extend(res.executions)
        conflict_total += res.execution_conflict_count
    return replace(
        base,
        executions=tuple(executions),
        snapshot_complete=complete,
        execution_conflict_count=conflict_total,
    )


def _scope_key_for_history(sym: str, key: OrderCorrelationKey) -> HistoryQueryScope:
    if key.order_id:
        return HistoryQueryScope(symbol=sym, order_id=key.order_id)
    if key.order_link_id:
        return HistoryQueryScope(symbol=sym, order_link_id=key.order_link_id)
    return HistoryQueryScope(symbol=sym)


def _infer_order_history_keys(
    plan: ReconciliationIntegrationPlan,
    *,
    open_orders: OpenOrdersReadResult | None,
) -> frozenset[OrderCorrelationKey]:
    extra: set[OrderCorrelationKey] = set(plan.order_history_keys)
    open_rows = open_orders.orders if open_orders and open_orders.ok else ()
    for key in plan.order_keys:
        if key in plan.order_history_keys or key in plan.execution_history_keys:
            continue
        if not key.has_ref():
            continue
        if find_open_order(open_rows, key) is None:
            extra.add(key)
    return frozenset(extra)


async def integrate_central_reconciliation_after_evidence(
    *,
    evidence: WsRestConfirmationEvidence,
    recovery_port: SnapshotComposeRestRecoveryPort,
    transport: object,
    scope: ReconciliationScope,
    profile: DirectionProfile,
    evaluator: CentralReconciliationEvaluator,
    plan: ReconciliationIntegrationPlan,
    active_connection_generation: int,
    expected_trade_generation: int | str,
    position_bundle: dict | None = None,
) -> IntegratedReconciliationOutcome:
    """Typed evidence only — no accounting, state machine, or order resubmit."""
    counts = SupplementalRestReadCounts()
    corr = evidence.confirmation_correlation_id or evidence.notification_correlation_id

    if evidence.status != WsRestConfirmationStatus.CONFIRMED:
        return IntegratedReconciliationOutcome(
            evidence=_blocked_evidence(scope, corr, ("ws_rest_not_confirmed",)),
            supplemental_reads=counts,
            skipped=True,
            skip_reason="ws_rest_not_confirmed",
        )
    if evidence.connection_generation != active_connection_generation:
        return IntegratedReconciliationOutcome(
            evidence=_blocked_evidence(scope, corr, ("stale_connection_generation",)),
            supplemental_reads=counts,
            skipped=True,
            skip_reason="stale_connection_generation",
        )
    if str(scope.trade_generation) != str(expected_trade_generation):
        return IntegratedReconciliationOutcome(
            evidence=_blocked_evidence(scope, corr, ("stale_trade_generation",)),
            supplemental_reads=counts,
            skipped=True,
            skip_reason="stale_trade_generation",
        )

    composed = find_compose_snapshot_for_evidence(recovery_port, evidence)
    open_orders = composed.open_orders if composed else None

    sym = scope.normalized_symbol()
    port = BybitRestSnapshotPort(transport)  # type: ignore[arg-type]
    auth = _HarnessAuthProbe()

    history_keys = _infer_order_history_keys(plan, open_orders=open_orders)
    order_hist_results: list[OrderHistoryReadResult] = []
    for key in sorted(history_keys, key=lambda k: (k.order_id or "", k.order_link_id or "")):
        hscope = _scope_key_for_history(sym, key)
        kwargs: dict[str, int] = {}
        if plan.max_order_history_pages is not None:
            kwargs["max_pages"] = plan.max_order_history_pages
        order_hist_results.append(port.read_order_history(auth, hscope, **kwargs))
        counts = replace(counts, order_history=counts.order_history + 1)

    exec_keys = plan.execution_history_keys
    exec_hist_results: list[ExecutionHistoryReadResult] = []
    for key in sorted(exec_keys, key=lambda k: (k.order_id or "", k.order_link_id or "")):
        escope = _scope_key_for_history(sym, key)
        ekwargs: dict[str, int] = {}
        if plan.max_execution_history_pages is not None:
            ekwargs["max_pages"] = plan.max_execution_history_pages
        exec_hist_results.append(port.read_execution_history(auth, escope, **ekwargs))
        counts = replace(counts, execution_history=counts.execution_history + 1)

    merged_order_history = _merge_order_history(order_hist_results)
    merged_exec_history = _merge_execution_history(exec_hist_results)

    ambiguities = tuple(
        replace(a, scope=scope) if a.scope != scope else a for a in plan.operation_ambiguities
    )
    extra_blockers: list[str] = []
    if ambiguities:
        extra_blockers.append("operation_ambiguous_no_resubmit")

    request = CentralReconciliationRequest(
        scope=scope,
        profile=profile,
        order_keys=plan.order_keys,
        open_orders=open_orders,
        order_history=merged_order_history,
        execution_history=merged_exec_history,
        position_bundle=position_bundle,
        acknowledged_orders=plan.acknowledged_orders,
        correlation_id=corr,
    )
    evidence_bundle = evaluator.evaluate(request)
    if ambiguities or extra_blockers:
        evidence_bundle = replace(
            evidence_bundle,
            operation_ambiguities=ambiguities,
            blockers=tuple(sorted(set(evidence_bundle.blockers + tuple(extra_blockers)))),
        )

    log_decision(
        ComponentId.RECONCILIATION,
        event_name="integrated_central_reconciliation",
        message="Harness integrated reconciliation completed",
        decision="complete" if evidence_bundle.rest_complete else "incomplete",
        inputs={
            "correlation_id": corr,
            "supplemental_order_history": counts.order_history,
            "supplemental_execution_history": counts.execution_history,
        },
        result={
            "blockers": list(evidence_bundle.blockers),
            "order_evidence_count": len(evidence_bundle.orders),
            "execution_evidence_count": len(evidence_bundle.executions),
        },
    )
    return IntegratedReconciliationOutcome(
        evidence=evidence_bundle,
        supplemental_reads=counts,
    )


def _blocked_evidence(scope: ReconciliationScope, correlation_id: str | None, blockers: tuple[str, ...]) -> CentralReconciliationEvidence:
    return CentralReconciliationEvidence(
        scope=scope,
        rest_complete=False,
        blockers=blockers,
        correlation_id=correlation_id,
    )


def sum_execution_qty_from_history(result: ExecutionHistoryReadResult | None) -> Decimal:
    if not result or not result.ok:
        return Decimal("0")
    total = Decimal("0")
    for row in result.executions:
        if row.exec_qty is not None:
            total += row.exec_qty
    return total