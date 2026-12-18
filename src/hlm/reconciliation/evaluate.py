"""Central reconciliation evaluator — typed evidence only."""

from __future__ import annotations

from dataclasses import dataclass

from hlm.core.direction.profile import DirectionProfile
from hlm.exchange.bybit.rest.models import (
    ExchangeReadOutcome,
    ExecutionHistoryReadResult,
    OpenOrdersReadResult,
    OrderHistoryReadResult,
)
from hlm.observability import ComponentId, log_decision

from .constants import OrderLifecycleState
from .contracts import LegRoleBinding, OrderCorrelationKey, ReconciliationScope
from .evidence_models import (
    CentralReconciliationEvidence,
    OrderReconciliationEvidence,
    PositionReconciliationEvidence,
)
from .execution_identity import ExecutionIdentityRegistry
from .order_state import classify_order_lifecycle, find_history_order, find_open_order


@dataclass(frozen=True, slots=True)
class CentralReconciliationRequest:
    scope: ReconciliationScope
    profile: DirectionProfile
    order_keys: tuple[OrderCorrelationKey, ...] = ()
    open_orders: OpenOrdersReadResult | None = None
    order_history: OrderHistoryReadResult | None = None
    execution_history: ExecutionHistoryReadResult | None = None
    position_bundle: dict | None = None
    acknowledged_orders: frozenset[str] = frozenset()
    correlation_id: str | None = None


class CentralReconciliationEvaluator:
    """Correlates REST reads into evidence; does not mutate accounting or authorize orders."""

    def __init__(self, *, execution_registry: ExecutionIdentityRegistry | None = None) -> None:
        self._executions = execution_registry or ExecutionIdentityRegistry()

    @property
    def execution_registry(self) -> ExecutionIdentityRegistry:
        return self._executions

    def evaluate(self, request: CentralReconciliationRequest) -> CentralReconciliationEvidence:
        scope = request.scope
        blockers: list[str] = []
        open_complete = _read_complete(request.open_orders)
        hist_complete = _history_complete(request.order_history)
        exec_complete = _history_complete_exec(request.execution_history)
        rest_complete = open_complete and hist_complete and exec_complete

        if request.open_orders and not open_complete:
            blockers.append("open_orders_incomplete")
        if request.order_history and not hist_complete:
            blockers.append("order_history_incomplete")
        if request.execution_history and not exec_complete:
            blockers.append("execution_history_incomplete")

        open_rows = request.open_orders.orders if request.open_orders and request.open_orders.ok else ()
        hist_rows = request.order_history.orders if request.order_history and request.order_history.ok else ()

        order_evidences: list[OrderReconciliationEvidence] = []
        for key in request.order_keys:
            if not key.has_ref():
                continue
            open_row = find_open_order(open_rows, key)
            hist_row = find_history_order(hist_rows, key)
            ack = (key.order_id or key.order_link_id or "") in request.acknowledged_orders
            if open_row is None and hist_row is None:
                if (not open_complete or not hist_complete) and not ack:
                    lifecycle = OrderLifecycleState.UNRESOLVED
                    reason = "missing_open_not_proof"
                    meta = {"via": "absent_open_book"}
                else:
                    lifecycle, reason, meta = classify_order_lifecycle(
                        open_order=None,
                        history_order=None,
                        transport_acknowledged=ack,
                        open_book_complete=open_complete,
                        history_complete=hist_complete,
                    )
            else:
                lifecycle, reason, meta = classify_order_lifecycle(
                    open_order=open_row,
                    history_order=hist_row,
                    transport_acknowledged=False,
                    open_book_complete=open_complete,
                    history_complete=hist_complete,
                )
            idx = key.position_idx
            if idx is None and open_row is not None:
                idx = open_row.position_idx
            elif idx is None and hist_row is not None:
                idx = hist_row.position_idx
            leg_role = LegRoleBinding.from_profile(idx, request.profile) if idx is not None else None
            cum = None
            leaves = None
            if open_row:
                cum, leaves = open_row.cum_exec_qty, open_row.leaves_qty
            elif hist_row:
                cum, leaves = hist_row.cum_exec_qty, hist_row.leaves_qty
            confirmed = lifecycle in (
                OrderLifecycleState.ACKNOWLEDGED,
                OrderLifecycleState.FILLED,
                OrderLifecycleState.PARTIALLY_FILLED,
                OrderLifecycleState.CANCELLED,
                OrderLifecycleState.REJECTED,
                OrderLifecycleState.OPEN,
            ) and reason not in ("missing_open_not_proof", "no_order_proof")
            conflicts: list[str] = []
            if open_row and hist_row:
                if normalize_status_pair(open_row.order_status, hist_row.order_status):
                    pass
                elif _status_conflict(open_row.order_status, hist_row.order_status):
                    conflicts.append("open_history_status_mismatch")
                    lifecycle = OrderLifecycleState.UNRESOLVED
                    reason = "conflicting_open_and_history"
                    confirmed = False
            order_evidences.append(
                OrderReconciliationEvidence(
                    scope=scope,
                    key=key,
                    leg_role=leg_role,
                    lifecycle=lifecycle,
                    confirmed=confirmed,
                    reason=reason,
                    cum_exec_qty=cum,
                    leaves_qty=leaves,
                    via=str(meta.get("via") or ""),
                    conflicts=tuple(conflicts),
                )
            )

        exec_evidences = []
        if request.execution_history and request.execution_history.ok:
            for row in request.execution_history.executions:
                idx = row.position_idx or 0
                leg_role = LegRoleBinding.from_profile(idx, request.profile) if idx else None
                ev = self._executions.evaluate_execution(scope, row, leg_role=leg_role)
                exec_evidences.append(ev)
            if request.execution_history.execution_conflict_count > 0:
                blockers.append("execution_history_conflicts")

        position_ev = None
        if request.position_bundle:
            position_ev = PositionReconciliationEvidence(
                scope=scope,
                source=str(request.position_bundle.get("source") or "position_authority"),
                long_state=str(request.position_bundle.get("long_state") or "") or None,
                short_state=str(request.position_bundle.get("short_state") or "") or None,
                freshness=str(request.position_bundle.get("freshness") or "") or None,
                confirmed=str(request.position_bundle.get("freshness") or "") == "fresh",
                reason=request.position_bundle.get("reason"),
            )

        bundle = CentralReconciliationEvidence(
            scope=scope,
            orders=tuple(order_evidences),
            executions=tuple(exec_evidences),
            position=position_ev,
            rest_complete=rest_complete,
            blockers=tuple(blockers),
            correlation_id=request.correlation_id,
        )
        log_decision(
            ComponentId.RECONCILIATION,
            event_name="central_reconciliation_evaluated",
            message="Central reconciliation evidence assembled",
            decision="complete" if rest_complete else "incomplete",
            inputs={
                "symbol": scope.normalized_symbol(),
                "trade_generation": scope.trade_generation,
                "order_count": len(order_evidences),
                "execution_count": len(exec_evidences),
            },
            result={"blockers": list(blockers), "rest_complete": rest_complete},
        )
        return bundle


def _read_complete(result: OpenOrdersReadResult | None) -> bool:
    if result is None:
        return True
    if result.outcome != ExchangeReadOutcome.SUCCESS:
        return False
    return result.snapshot_complete and result.pagination_complete


def _history_complete(result: OrderHistoryReadResult | None) -> bool:
    if result is None:
        return True
    if result.outcome != ExchangeReadOutcome.SUCCESS:
        return False
    return result.snapshot_complete and not (result.stats and not result.stats.pagination_complete)


def _history_complete_exec(result: ExecutionHistoryReadResult | None) -> bool:
    if result is None:
        return True
    if result.outcome != ExchangeReadOutcome.SUCCESS:
        return False
    return result.snapshot_complete and not (result.stats and not result.stats.pagination_complete)


def normalize_status_pair(a: str, b: str) -> bool:
    from .constants import normalize_order_status

    return normalize_order_status(a) == normalize_order_status(b)


def _status_conflict(open_st: str, hist_st: str) -> bool:
    from .constants import OPEN_STATUSES, TERMINAL_STATUSES, normalize_order_status

    o = normalize_order_status(open_st)
    h = normalize_order_status(hist_st)
    if o == h:
        return False
    if o in TERMINAL_STATUSES and h in TERMINAL_STATUSES:
        return True
    if o in OPEN_STATUSES and h in TERMINAL_STATUSES and h in ("filled", "cancelled", "rejected"):
        return True
    return False