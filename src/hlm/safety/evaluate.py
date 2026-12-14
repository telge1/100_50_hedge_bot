"""Central execution authorization evaluation (fail-closed, no competing engine)."""

from __future__ import annotations

from typing import Callable

from hlm.core.direction.profile import DirectionProfile

from .models import (
    CentralSafetyPolicy,
    CoordinatorAuthorizationSnapshot,
    ExecutionAuthorizationCredential,
    ExecutionSafetyRequest,
    ExecutionSessionBinding,
)
from .rejection_codes import (
    AUTH_COORDINATOR,
    AUTH_COORDINATOR_EVAL,
    AUTH_CREDENTIAL_BINDING_MISMATCH,
    AUTH_EXCHANGE_EVIDENCE_REQUIRED,
    AUTH_EXCHANGE_WRITES,
    AUTH_FOREIGN_ORDER_ID,
    AUTH_FOREIGN_ORDER_LINK,
    AUTH_OWNERSHIP_CHECK_REQUIRED,
    AUTH_REAL_NOT_ARMED,
    AUTH_SESSION_BINDING_REQUIRED,
    AUTH_SESSION_EVIDENCE_MISSING,
    AUTH_SETUP_MISMATCH,
    AUTH_SHORT_PRIMARY_BLOCKED,
    AUTH_STALE_AUTHORIZATION_SNAPSHOT,
    AUTH_STALE_TRADE_GENERATION,
)
from .risk import classify_operation_risk

OrderLinkOwnershipCheck = Callable[[str, str], bool]
OrderIdOwnershipCheck = Callable[[str, str], bool]
"""(setup_id, order_id) → owned by setup when link id unavailable."""


def validate_credential_binding(
    credential: ExecutionAuthorizationCredential,
    request: ExecutionSafetyRequest,
) -> str | None:
    if credential.operation_id != request.operation_id:
        return AUTH_CREDENTIAL_BINDING_MISMATCH
    if credential.correlation_id != request.correlation_id:
        return AUTH_CREDENTIAL_BINDING_MISMATCH
    if credential.symbol != request.symbol.upper():
        return AUTH_CREDENTIAL_BINDING_MISMATCH
    if credential.profile_name != request.profile.name:
        return AUTH_CREDENTIAL_BINDING_MISMATCH
    if credential.operation_kind != request.operation_kind:
        return AUTH_CREDENTIAL_BINDING_MISMATCH
    if credential.setup_id != (request.setup_id or ""):
        return AUTH_CREDENTIAL_BINDING_MISMATCH
    if credential.trade_generation != request.trade_generation:
        return AUTH_CREDENTIAL_BINDING_MISMATCH
    if credential.immutable_fingerprint != request.immutable_fingerprint:
        return AUTH_CREDENTIAL_BINDING_MISMATCH
    return None


def _validate_legacy_context(
    request: ExecutionSafetyRequest,
    credential: ExecutionAuthorizationCredential,
) -> str | None:
    ctx = credential.context
    profile = request.profile
    if not ctx.coordinator_trading_authorized:
        return AUTH_COORDINATOR
    if not ctx.exchange_writes_allowed:
        return AUTH_EXCHANGE_WRITES
    if not ctx.real_execution_armed:
        return AUTH_REAL_NOT_ARMED
    if profile.is_short_primary() and not ctx.short_primary_real_permitted:
        return AUTH_SHORT_PRIMARY_BLOCKED
    if (
        ctx.authorized_trade_generation is not None
        and request.trade_generation is not None
        and request.trade_generation != ctx.authorized_trade_generation
    ):
        return AUTH_STALE_AUTHORIZATION_SNAPSHOT
    return None


def _validate_coordinator_snapshot(snapshot: CoordinatorAuthorizationSnapshot | None) -> str | None:
    if snapshot is None:
        return None
    if not snapshot.authorized:
        return snapshot.reason or AUTH_COORDINATOR_EVAL
    return None


def evaluate_central_execution_safety(
    request: ExecutionSafetyRequest,
    credential: ExecutionAuthorizationCredential,
    *,
    policy: CentralSafetyPolicy,
    session: ExecutionSessionBinding | None,
    order_link_belongs_to_setup: OrderLinkOwnershipCheck | None = None,
    order_id_belongs_to_setup: OrderIdOwnershipCheck | None = None,
) -> str | None:
    """Return rejection code or None when all central safety checks pass."""
    binding_err = validate_credential_binding(credential, request)
    if binding_err:
        return binding_err

    ctx_err = _validate_legacy_context(request, credential)
    if ctx_err:
        return ctx_err

    coord_err = _validate_coordinator_snapshot(request.coordinator)
    if coord_err:
        return coord_err

    if policy.session_binding_required:
        if session is None:
            return AUTH_SESSION_BINDING_REQUIRED
        if not request.setup_id or request.trade_generation is None:
            return AUTH_SESSION_EVIDENCE_MISSING
        if request.setup_id != session.active_setup_id:
            return AUTH_SETUP_MISMATCH
        if request.trade_generation != session.active_trade_generation:
            return AUTH_STALE_TRADE_GENERATION

    setup = request.setup_id or ""
    if request.order_link_id and policy.ownership_check_required_when_link_present:
        if order_link_belongs_to_setup is None:
            return AUTH_OWNERSHIP_CHECK_REQUIRED
        if not order_link_belongs_to_setup(setup, request.order_link_id):
            return AUTH_FOREIGN_ORDER_LINK

    if (
        policy.ownership_by_order_id_for_amend_cancel
        and request.operation_kind in ("amend", "cancel")
        and request.target_order_id
        and not request.order_link_id
    ):
        if order_id_belongs_to_setup is None:
            return AUTH_OWNERSHIP_CHECK_REQUIRED
        if not order_id_belongs_to_setup(setup, request.target_order_id):
            return AUTH_FOREIGN_ORDER_ID

    risk = classify_operation_risk(request)
    if (
        policy.exchange_evidence_required_for_risk_increasing
        and risk.value == "risk_increasing"
        and not request.exchange_evidence_confirmed
    ):
        return AUTH_EXCHANGE_EVIDENCE_REQUIRED

    return None