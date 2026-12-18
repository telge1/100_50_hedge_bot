"""Build credentials bound to a fully materialized safety request."""

from __future__ import annotations

from .models import AuthorizationContext, ExecutionAuthorizationCredential, ExecutionSafetyRequest


def credential_for_safety_request(
    context: AuthorizationContext,
    request: ExecutionSafetyRequest,
) -> ExecutionAuthorizationCredential:
    return ExecutionAuthorizationCredential.for_operation(
        context,
        operation_id=request.operation_id,
        correlation_id=request.correlation_id,
        symbol=request.symbol,
        profile=request.profile,
        operation_kind=request.operation_kind,
        setup_id=request.setup_id or "",
        trade_generation=int(request.trade_generation or 0),
        immutable_fingerprint=request.immutable_fingerprint,
    )