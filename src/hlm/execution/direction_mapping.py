"""Map DirectionProfile to Bybit order leg parameters."""

from __future__ import annotations

from hlm.core.direction.models import DIRECTION_DOWN, DIRECTION_UP
from hlm.core.direction.profile import (
    DirectionProfile,
    planned_initial_hedge_open_trigger_direction,
)

from .models import AmendOrderRequest, CancelOrderRequest, CreateOrderRequest, OperationIdentity, OrderType


def bybit_trigger_direction_int(profile: DirectionProfile, *, purpose: str = "hedge_open") -> int:
    """Integer triggerDirection for conditional hedge opens (parity with order_engine defaults)."""
    if purpose == "hedge_close_reduce":
        # Buy reduce-only close on short leg (idx=2): rising trigger
        if profile.is_long_primary():
            return 1
        return 1
    planned = planned_initial_hedge_open_trigger_direction(profile)
    if planned == DIRECTION_DOWN:
        return 2
    if planned == DIRECTION_UP:
        return 1
    return 1


def build_primary_market_open(
    profile: DirectionProfile,
    *,
    symbol: str,
    qty: str,
    identity: OperationIdentity,
    order_link_id: str | None = None,
    exchange_evidence_confirmed: bool = False,
) -> CreateOrderRequest:
    return CreateOrderRequest(
        symbol=symbol.upper(),
        side=profile.primary_open_side,
        position_idx=profile.primary_position_idx,
        qty=qty,
        order_type=OrderType.MARKET,
        identity=identity,
        direction_profile=profile,
        reduce_only=False,
        order_link_id=order_link_id,
        exchange_evidence_confirmed=exchange_evidence_confirmed,
    )


def build_hedge_stop_market_open(
    profile: DirectionProfile,
    *,
    symbol: str,
    qty: str,
    trigger_price: str,
    identity: OperationIdentity,
    order_link_id: str | None = None,
    trigger_direction: int | None = None,
    exchange_evidence_confirmed: bool = False,
) -> CreateOrderRequest:
    trig = trigger_direction if trigger_direction is not None else bybit_trigger_direction_int(profile)
    return CreateOrderRequest(
        symbol=symbol.upper(),
        side=profile.hedge_open_side,
        position_idx=profile.hedge_position_idx,
        qty=qty,
        order_type=OrderType.MARKET,
        identity=identity,
        direction_profile=profile,
        reduce_only=False,
        trigger_price=trigger_price,
        trigger_direction=trig,
        order_link_id=order_link_id,
        exchange_evidence_confirmed=exchange_evidence_confirmed,
    )


def build_hedge_reduce_only_close(
    profile: DirectionProfile,
    *,
    symbol: str,
    qty: str,
    trigger_price: str,
    identity: OperationIdentity,
    order_link_id: str | None = None,
) -> CreateOrderRequest:
    trig = bybit_trigger_direction_int(profile, purpose="hedge_close_reduce")
    return CreateOrderRequest(
        symbol=symbol.upper(),
        side=profile.hedge_close_side,
        position_idx=profile.hedge_position_idx,
        qty=qty,
        order_type=OrderType.MARKET,
        identity=identity,
        direction_profile=profile,
        reduce_only=True,
        trigger_price=trigger_price,
        trigger_direction=trig,
        order_link_id=order_link_id,
    )


def build_rehedge_trigger_amend(
    profile: DirectionProfile,
    *,
    symbol: str,
    order_id: str,
    trigger_price: str | None = None,
    qty: str | None = None,
    identity: OperationIdentity,
    order_link_id: str | None = None,
) -> AmendOrderRequest:
    return AmendOrderRequest(
        symbol=symbol.upper(),
        order_id=order_id,
        identity=identity,
        direction_profile=profile,
        qty=qty,
        trigger_price=trigger_price,
        order_link_id=order_link_id,
    )


def build_amend_price(
    profile: DirectionProfile,
    *,
    symbol: str,
    order_id: str,
    price: str,
    identity: OperationIdentity,
    order_link_id: str | None = None,
) -> AmendOrderRequest:
    return AmendOrderRequest(
        symbol=symbol.upper(),
        order_id=order_id,
        identity=identity,
        direction_profile=profile,
        price=price,
        order_link_id=order_link_id,
    )


def build_cancel(
    profile: DirectionProfile,
    *,
    symbol: str,
    order_id: str | None,
    identity: OperationIdentity,
    order_link_id: str | None = None,
) -> CancelOrderRequest:
    return CancelOrderRequest(
        symbol=symbol.upper(),
        order_id=order_id,
        identity=identity,
        direction_profile=profile,
        order_link_id=order_link_id,
    )