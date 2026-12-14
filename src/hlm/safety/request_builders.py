"""Build ExecutionSafetyRequest from execution layer requests."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .fingerprint import fingerprint_amend, fingerprint_cancel, fingerprint_create, fingerprint_trading_stop
from .models import ExecutionSafetyRequest

if TYPE_CHECKING:
    from hlm.execution.models import AmendOrderRequest, CancelOrderRequest, CreateOrderRequest, TradingStopRequest


def safety_request_from_create(request: CreateOrderRequest) -> ExecutionSafetyRequest:
    ident = request.identity
    link = ident.order_link_id or request.order_link_id
    fp = fingerprint_create(
        symbol=request.symbol,
        side=request.side,
        position_idx=request.position_idx,
        qty=request.qty,
        order_type=request.order_type.value,
        reduce_only=request.reduce_only,
        price=request.price,
        trigger_price=request.trigger_price,
        trigger_direction=request.trigger_direction,
        order_link_id=link,
    )
    return ExecutionSafetyRequest(
        operation_kind="create",
        symbol=request.symbol,
        profile=request.direction_profile,
        operation_id=ident.operation_id,
        correlation_id=ident.correlation_id,
        setup_id=ident.setup_id,
        trade_generation=ident.trade_generation,
        order_link_id=link,
        reduce_only=request.reduce_only,
        exchange_evidence_confirmed=request.exchange_evidence_confirmed,
        immutable_fingerprint=fp,
    )


def safety_request_from_amend(request: AmendOrderRequest) -> ExecutionSafetyRequest:
    ident = request.identity
    link = ident.order_link_id or request.order_link_id
    fp = fingerprint_amend(
        symbol=request.symbol,
        order_id=request.order_id,
        price=request.price,
        qty=request.qty,
        trigger_price=request.trigger_price,
    )
    return ExecutionSafetyRequest(
        operation_kind="amend",
        symbol=request.symbol,
        profile=request.direction_profile,
        operation_id=ident.operation_id,
        correlation_id=ident.correlation_id,
        setup_id=ident.setup_id,
        trade_generation=ident.trade_generation,
        order_link_id=link,
        target_order_id=request.order_id,
        immutable_fingerprint=fp,
    )


def safety_request_from_trading_stop(request: TradingStopRequest) -> ExecutionSafetyRequest:
    ident = request.identity
    fp = fingerprint_trading_stop(
        symbol=request.symbol,
        position_idx=request.position_idx,
        take_profit=request.take_profit,
        stop_loss=request.stop_loss,
    )
    return ExecutionSafetyRequest(
        operation_kind="trading_stop",
        symbol=request.symbol,
        profile=request.direction_profile,
        operation_id=ident.operation_id,
        correlation_id=ident.correlation_id,
        setup_id=ident.setup_id,
        trade_generation=ident.trade_generation,
        order_link_id=ident.order_link_id,
        immutable_fingerprint=fp,
    )


def safety_request_from_cancel(request: CancelOrderRequest) -> ExecutionSafetyRequest:
    ident = request.identity
    link = ident.order_link_id or request.order_link_id
    fp = fingerprint_cancel(symbol=request.symbol, order_id=request.order_id)
    return ExecutionSafetyRequest(
        operation_kind="cancel",
        symbol=request.symbol,
        profile=request.direction_profile,
        operation_id=ident.operation_id,
        correlation_id=ident.correlation_id,
        setup_id=ident.setup_id,
        trade_generation=ident.trade_generation,
        order_link_id=link,
        target_order_id=request.order_id,
        immutable_fingerprint=fp,
    )