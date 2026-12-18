"""Central execution safety models (Phase 3a.3)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from hlm.core.direction.profile import DirectionProfile


class OperationRiskClass(str, Enum):
    """Mirrors legacy coordinator semantics — no new emergency rules."""

    RISK_INCREASING = "risk_increasing"
    RISK_REDUCING = "risk_reducing"
    RISK_NEUTRAL = "risk_neutral"


@dataclass(frozen=True, slots=True)
class AuthorizationContext:
    """Snapshot of legacy guard outputs — injected at boundary, not recomputed here."""

    coordinator_trading_authorized: bool
    exchange_writes_allowed: bool
    real_execution_armed: bool
    short_primary_real_permitted: bool = False
    authorized_trade_generation: int | None = None


@dataclass(frozen=True, slots=True)
class ExecutionSessionBinding:
    active_setup_id: str
    active_trade_generation: int


@dataclass(frozen=True, slots=True)
class CoordinatorAuthorizationSnapshot:
    """Outcome shape compatible with ``require_coordinator_write_authorization`` (subset)."""

    authorized: bool
    enforcement: str = "on"
    action: str | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class ExecutionAuthorizationCredential:
    """
    Single-operation credential — must match the request being submitted.

    Prevents reuse across operation, symbol, session, direction, or generation.
    """

    context: AuthorizationContext
    operation_id: str
    correlation_id: str
    symbol: str
    profile_name: str
    operation_kind: str
    setup_id: str
    trade_generation: int
    immutable_fingerprint: str
    coordinator_action: str | None = None

    @staticmethod
    def for_operation(
        context: AuthorizationContext,
        *,
        operation_id: str,
        correlation_id: str,
        symbol: str,
        profile: DirectionProfile,
        operation_kind: str,
        setup_id: str,
        trade_generation: int,
        immutable_fingerprint: str,
        coordinator_action: str | None = None,
    ) -> ExecutionAuthorizationCredential:
        return ExecutionAuthorizationCredential(
            context=context,
            operation_id=operation_id,
            correlation_id=correlation_id,
            symbol=symbol.upper(),
            profile_name=profile.name,
            operation_kind=operation_kind,
            setup_id=setup_id,
            trade_generation=trade_generation,
            immutable_fingerprint=immutable_fingerprint,
            coordinator_action=coordinator_action,
        )


@dataclass(frozen=True, slots=True)
class CentralSafetyPolicy:
    """Fail-closed defaults for session-bound REAL trading operations."""

    session_binding_required: bool = True
    ownership_check_required_when_link_present: bool = True
    ownership_by_order_id_for_amend_cancel: bool = True
    exchange_evidence_required_for_risk_increasing: bool = True


@dataclass(frozen=True, slots=True)
class ExecutionSafetyRequest:
    operation_kind: str
    symbol: str
    profile: DirectionProfile
    operation_id: str
    correlation_id: str
    setup_id: str | None
    trade_generation: int | None
    order_link_id: str | None
    target_order_id: str | None = None
    immutable_fingerprint: str = ""
    reduce_only: bool = False
    coordinator: CoordinatorAuthorizationSnapshot | None = None
    exchange_evidence_confirmed: bool = False