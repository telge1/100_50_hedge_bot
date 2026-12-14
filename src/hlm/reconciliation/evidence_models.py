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
    reason: str | None = None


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
    position: PositionReconciliationEvidence | None = None
    rest_complete: bool = True
    blockers: tuple[str, ...] = ()
    correlation_id: str | None = None