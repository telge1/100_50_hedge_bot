"""Typed central execution requests and results (Phase 3a.1 foundation)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from uuid import uuid4

from hlm.core.direction.profile import DirectionProfile
from hlm.safety.models import AuthorizationContext


class OrderType(str, Enum):
    MARKET = "Market"
    LIMIT = "Limit"


class OperationKind(str, Enum):
    CREATE = "create"
    AMEND = "amend"
    CANCEL = "cancel"
    TRADING_STOP = "trading_stop"


class ExecutionOutcomePhase(str, Enum):
    """Transport-level phase — not fill or terminal order state."""

    AUTHORIZATION_REJECTED = "authorization_rejected"
    TRANSPORT_REJECTED = "transport_rejected"
    EXCHANGE_REJECTED = "exchange_rejected"
    ACK_ACCEPTED = "ack_accepted"
    ACK_AMBIGUOUS = "ack_ambiguous"


@dataclass(frozen=True, slots=True)
class OperationIdentity:
    """Correlation for observability and future idempotency keys."""

    operation_id: str
    correlation_id: str
    setup_id: str | None = None
    trade_generation: int | None = None
    order_link_id: str | None = None

    @staticmethod
    def new(
        *,
        setup_id: str | None = None,
        trade_generation: int | None = None,
        order_link_id: str | None = None,
        correlation_id: str | None = None,
    ) -> OperationIdentity:
        cid = correlation_id or uuid4().hex
        digest = __import__("hashlib").sha256(cid.encode("utf-8")).hexdigest()[:16]
        return OperationIdentity(
            operation_id=f"cex-{digest}",
            correlation_id=cid,
            setup_id=setup_id,
            trade_generation=trade_generation,
            order_link_id=order_link_id,
        )


@dataclass(frozen=True, slots=True)
class CreateOrderRequest:
    symbol: str
    side: str
    position_idx: int
    qty: str
    order_type: OrderType
    identity: OperationIdentity
    direction_profile: DirectionProfile
    reduce_only: bool = False
    price: str | None = None
    trigger_price: str | None = None
    trigger_direction: int | None = None
    trigger_by: str = "LastPrice"
    order_id: str | None = None
    order_link_id: str | None = None
    exchange_evidence_confirmed: bool = False


@dataclass(frozen=True, slots=True)
class AmendOrderRequest:
    symbol: str
    order_id: str
    identity: OperationIdentity
    direction_profile: DirectionProfile
    price: str | None = None
    qty: str | None = None
    trigger_price: str | None = None
    order_link_id: str | None = None


@dataclass(frozen=True, slots=True)
class TradingStopRequest:
    symbol: str
    position_idx: int
    identity: OperationIdentity
    direction_profile: DirectionProfile
    take_profit: str | None = None
    stop_loss: str | None = None


@dataclass(frozen=True, slots=True)
class CancelOrderRequest:
    symbol: str
    identity: OperationIdentity
    direction_profile: DirectionProfile
    order_id: str | None = None
    order_link_id: str | None = None


@dataclass(frozen=True, slots=True)
class TransportExchangeResponse:
    """Raw transport outcome before V2 result mapping."""

    phase: ExecutionOutcomePhase
    ret_code: int | None = None
    ret_msg: str | None = None
    order_id: str | None = None
    order_link_id: str | None = None
    endpoint: str = ""
    canonical_function: str = ""
    http_status: int | None = None
    dry_run: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ExecutionOperationResult:
    """
    Operation acknowledgement from the write transport.

    ``exchange_acknowledged`` means create/amend/cancel was accepted by the API layer.
    It does **not** prove fill, partial fill, or final open-order state.
    """

    kind: OperationKind
    phase: ExecutionOutcomePhase
    identity: OperationIdentity
    exchange_acknowledged: bool
    fill_confirmed: bool
    order_id: str | None
    order_link_id: str | None
    ret_code: int | None = None
    ret_msg: str | None = None
    authorization_rejection: str | None = None
    endpoint: str = ""
    canonical_function: str = ""
    dry_run: bool = False

    @property
    def ok(self) -> bool:
        return self.phase == ExecutionOutcomePhase.ACK_ACCEPTED and self.exchange_acknowledged