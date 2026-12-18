"""Shared credential builders for execution/safety tests (Phase 3a.4)."""

from __future__ import annotations

from hlm.execution.models import AmendOrderRequest, CancelOrderRequest, CreateOrderRequest
from hlm.safety.credential_factory import credential_for_safety_request
from hlm.safety.models import AuthorizationContext, ExecutionAuthorizationCredential
from hlm.safety.request_builders import (
    safety_request_from_amend,
    safety_request_from_cancel,
    safety_request_from_create,
)


def credential_for_create(
    context: AuthorizationContext,
    request: CreateOrderRequest,
) -> ExecutionAuthorizationCredential:
    return credential_for_safety_request(context, safety_request_from_create(request))


def credential_for_amend(
    context: AuthorizationContext,
    request: AmendOrderRequest,
) -> ExecutionAuthorizationCredential:
    return credential_for_safety_request(context, safety_request_from_amend(request))


def credential_for_cancel(
    context: AuthorizationContext,
    request: CancelOrderRequest,
) -> ExecutionAuthorizationCredential:
    return credential_for_safety_request(context, safety_request_from_cancel(request))