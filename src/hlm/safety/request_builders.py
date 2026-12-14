"""Build ExecutionSafetyRequest from execution layer requests."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .models import ExecutionSafetyRequest

if TYPE_CHECKING:
    from hlm.execution.models import AmendOrderRequest, CancelOrderRequest, CreateOrderRequest


def safety_request_from_create(request: CreateOrderRequest) -> ExecutionSafetyRequest:
    ident = request.identity
    return ExecutionSafetyRequest(
        operation_kind="create",
        symbol=request.symbol,
        profile=request.direction_profile,
        operation_id=ident.operation_id,
        correlation_id=ident.correlation_id,
        setup_id=ident.setup_id,
        trade_generation=ident.trade_generation,
        order_link_id=ident.order_link_id or request.order_link_id,
        reduce_only=request.reduce_only,
        exchange_evidence_confirmed=request.exchange_evidence_confirmed,
    )


def safety_request_from_amend(request: AmendOrderRequest) -> ExecutionSafetyRequest:
    ident = request.identity
    return ExecutionSafetyRequest(
        operation_kind="amend",
        symbol=request.symbol,
        profile=request.direction_profile,
        operation_id=ident.operation_id,
        correlation_id=ident.correlation_id,
        setup_id=ident.setup_id,
        trade_generation=ident.trade_generation,
        order_link_id=ident.order_link_id or request.order_link_id,
    )


def safety_request_from_cancel(request: CancelOrderRequest) -> ExecutionSafetyRequest:
    ident = request.identity
    return ExecutionSafetyRequest(
        operation_kind="cancel",
        symbol=request.symbol,
        profile=request.direction_profile,
        operation_id=ident.operation_id,
        correlation_id=ident.correlation_id,
        setup_id=ident.setup_id,
        trade_generation=ident.trade_generation,
        order_link_id=ident.order_link_id or request.order_link_id,
    )