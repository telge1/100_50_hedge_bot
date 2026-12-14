"""Injectable execution transport (fake in CI; legacy OM adapter in future cutover)."""

from __future__ import annotations

from typing import Protocol

from .models import (
    AmendOrderRequest,
    CancelOrderRequest,
    CreateOrderRequest,
    TradingStopRequest,
    TransportExchangeResponse,
)


class ExecutionTransportPort(Protocol):
    def create_order(self, request: CreateOrderRequest) -> TransportExchangeResponse: ...

    def amend_order(self, request: AmendOrderRequest) -> TransportExchangeResponse: ...

    def cancel_order(self, request: CancelOrderRequest) -> TransportExchangeResponse: ...

    def set_trading_stop(self, request: TradingStopRequest) -> TransportExchangeResponse: ...