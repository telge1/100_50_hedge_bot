"""Central execution foundation (Phase 3a.1)."""

from .authorization import (
    AUTH_COORDINATOR,
    AUTH_EXCHANGE_WRITES,
    AUTH_REAL_NOT_ARMED,
    AUTH_SHORT_PRIMARY_BLOCKED,
    validate_execution_authorization,
)
from .canonical_ops_transport import CanonicalOrderOperationsTransport
from .direction_mapping import (
    build_amend_price,
    build_cancel,
    build_hedge_reduce_only_close,
    build_hedge_stop_market_open,
    build_primary_market_open,
    build_rehedge_trigger_amend,
    bybit_trigger_direction_int,
)
from .session import (
    AUTH_FOREIGN_ORDER_LINK,
    AUTH_SETUP_MISMATCH,
    AUTH_STALE_TRADE_GENERATION,
    ExecutionSessionBinding,
)
from .legacy_responsibilities import (
    CANONICAL_ORDER_MANAGER,
    CENTRAL_OPS_BRIDGE,
    EXECUTION_TRACE,
    IDEMPOTENCY_NOTE,
    ORDER_LINK_OWNERSHIP,
    REAL_EXECUTOR,
)
from .models import (
    AmendOrderRequest,
    AuthorizationContext,
    CancelOrderRequest,
    CreateOrderRequest,
    ExecutionOperationResult,
    ExecutionOutcomePhase,
    OperationIdentity,
    OperationKind,
    OrderType,
    TransportExchangeResponse,
)
from .integrated_trading_pipeline import IntegratedTradingExecutionPipeline
from .port import CentralExecutionPort
from .transport import ExecutionTransportPort

__all__ = [
    "AUTH_COORDINATOR",
    "AUTH_EXCHANGE_WRITES",
    "AUTH_REAL_NOT_ARMED",
    "AUTH_SHORT_PRIMARY_BLOCKED",
    "AmendOrderRequest",
    "AuthorizationContext",
    "CANONICAL_ORDER_MANAGER",
    "CENTRAL_OPS_BRIDGE",
    "CancelOrderRequest",
    "CentralExecutionPort",
    "CreateOrderRequest",
    "EXECUTION_TRACE",
    "ExecutionOperationResult",
    "ExecutionOutcomePhase",
    "ExecutionTransportPort",
    "IntegratedTradingExecutionPipeline",
    "IDEMPOTENCY_NOTE",
    "OPERATION_KIND",
    "OperationIdentity",
    "OperationKind",
    "ORDER_LINK_OWNERSHIP",
    "OrderType",
    "REAL_EXECUTOR",
    "TransportExchangeResponse",
    "build_amend_price",
    "build_cancel",
    "build_hedge_reduce_only_close",
    "build_hedge_stop_market_open",
    "AUTH_FOREIGN_ORDER_LINK",
    "AUTH_SETUP_MISMATCH",
    "AUTH_STALE_TRADE_GENERATION",
    "CanonicalOrderOperationsTransport",
    "ExecutionSessionBinding",
    "build_primary_market_open",
    "build_rehedge_trigger_amend",
    "bybit_trigger_direction_int",
    "validate_execution_authorization",
]

# Backward-friendly alias
OPERATION_KIND = OperationKind