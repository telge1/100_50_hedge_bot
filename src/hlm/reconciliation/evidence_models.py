"""Typed central reconciliation evidence (read-only, no mutations)."""

from __future__ import annotations

from dataclasses import dataclass, field

from .constants import OrderLifecycleState
from .contracts import ExecutionCorrelationKey, LegRoleBinding, OrderCorrelationKey, ReconciliationScope


@dataclass(frozen=True, slots=True)
class OrderReconciliationEvidence:
    scope: ReconciliationScope
    key: OrderCorrelationKey
    leg_role: LegRoleBinding | None
    lifecycle: OrderLifecycleState
    confirmed: bool
    reason: str | None
    cum_exec_qty: str | None
    leaves_qty: str | None
    via: str | None
    conflicts: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ExecutionReconciliationEvidence:
    scope: ReconciliationScope
    key: ExecutionCorrelationKey
    leg_role: LegRoleBinding | None
    known_identity: bool
    duplicate_of_prior: bool
    conflicting_identity: bool
    exec_qty: str | None
    exec_price: str | None
    order_status_hint: str | None
    exec_fee: str | None = None
    fee_currency: str | None = None
    exec_time_ms: str | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class OperationAmbiguityEvidence:
    """Unresolved create/amend/cancel — evidence only; resubmit never authorized here."""

    scope: ReconciliationScope
    operation_kind: str
    key: OrderCorrelationKey
    unresolved: bool
    reason: str


@dataclass(frozen=True, slots=True)
class PositionReconciliationEvidence:
    scope: ReconciliationScope
    source: str
    long_state: str | None
    short_state: str | None
    freshness: str | None
    confirmed: bool
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class CentralReconciliationEvidence:
    """Bundle of correlated evidence for one evaluation pass."""

    scope: ReconciliationScope
    orders: tuple[OrderReconciliationEvidence, ...] = ()
    executions: tuple[ExecutionReconciliationEvidence, ...] = ()
    operation_ambiguities: tuple[OperationAmbiguityEvidence, ...] = ()
    position: PositionReconciliationEvidence | None = None
    rest_complete: bool = True
    blockers: tuple[str, ...] = ()
    correlation_id: str | None = None