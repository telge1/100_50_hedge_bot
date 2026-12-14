"""ExecutionTransportPort adapter over order_engine.CentralOrderOperations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .canonical_ops_routing import (
    dispatch_amend_via_canonical_ops,
    dispatch_cancel_via_canonical_ops,
    dispatch_create_via_canonical_ops,
    dispatch_trading_stop_via_canonical_ops,
)
from .exchange_result_mapping import map_exchange_call_result
from .models import (
    AmendOrderRequest,
    CancelOrderRequest,
    CreateOrderRequest,
    ExecutionOutcomePhase,
    TradingStopRequest,
    TransportExchangeResponse,
)
from .transport import ExecutionTransportPort

if TYPE_CHECKING:
    from order_engine.operations_v1 import CentralOrderOperations


class CanonicalOrderOperationsTransport(ExecutionTransportPort):
    """Narrow adapter — reuses canonical OM via CentralOrderOperations (no second OM)."""

    def __init__(self, ops: CentralOrderOperations) -> None:
        self._ops = ops

    def create_order(self, request: CreateOrderRequest) -> TransportExchangeResponse:
        try:
            raw = dispatch_create_via_canonical_ops(self._ops, request)
        except Exception as exc:
            return TransportExchangeResponse(
                phase=ExecutionOutcomePhase.TRANSPORT_REJECTED,
                ret_msg=str(exc),
            )
        return map_exchange_call_result(raw)

    def amend_order(self, request: AmendOrderRequest) -> TransportExchangeResponse:
        try:
            raw = dispatch_amend_via_canonical_ops(self._ops, request)
        except Exception as exc:
            return TransportExchangeResponse(
                phase=ExecutionOutcomePhase.TRANSPORT_REJECTED,
                ret_msg=str(exc),
            )
        if raw.error == "missing_order_id":
            return TransportExchangeResponse(
                phase=ExecutionOutcomePhase.TRANSPORT_REJECTED,
                ret_msg=raw.ret_msg,
                endpoint=raw.endpoint,
            )
        return map_exchange_call_result(raw)

    def set_trading_stop(self, request: TradingStopRequest) -> TransportExchangeResponse:
        try:
            raw = dispatch_trading_stop_via_canonical_ops(self._ops, request)
        except Exception as exc:
            return TransportExchangeResponse(
                phase=ExecutionOutcomePhase.TRANSPORT_REJECTED,
                ret_msg=str(exc),
            )
        return map_exchange_call_result(raw)

    def cancel_order(self, request: CancelOrderRequest) -> TransportExchangeResponse:
        try:
            raw = dispatch_cancel_via_canonical_ops(self._ops, request)
        except Exception as exc:
            return TransportExchangeResponse(
                phase=ExecutionOutcomePhase.TRANSPORT_REJECTED,
                ret_msg=str(exc),
            )
        if raw.error == "missing_order_id":
            return TransportExchangeResponse(
                phase=ExecutionOutcomePhase.TRANSPORT_REJECTED,
                ret_msg=raw.ret_msg,
                endpoint=raw.endpoint,
            )
        return map_exchange_call_result(raw)