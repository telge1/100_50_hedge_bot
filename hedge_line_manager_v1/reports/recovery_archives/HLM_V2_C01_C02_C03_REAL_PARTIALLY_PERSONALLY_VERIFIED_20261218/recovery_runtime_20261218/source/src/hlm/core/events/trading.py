"""Normalized trading event shapes (transport-agnostic; no I/O)."""

from __future__ import annotations

from typing import Any, Literal, TypedDict


class CoordinatorTickEvent(TypedDict, total=False):
    kind: Literal["coordinator_tick"]
    symbol: str
    live_setup_id: str
    trade_generation: int | None


class ExchangeFillEvent(TypedDict, total=False):
    kind: Literal["exchange_fill"]
    execution_id: str
    order_id: str
    order_link_id: str | None
    symbol: str
    action: str
    qty: str
    fill_price: str
    fee: str
    trade_generation: int


class OrderStatusEvent(TypedDict, total=False):
    kind: Literal["order_status"]
    order_id: str
    order_link_id: str | None
    order_status: str
    cum_exec_qty: str


class PositionRestSnapshotEvent(TypedDict, total=False):
    kind: Literal["position_rest_snapshot"]
    symbol: str
    long_qty: str
    short_qty: str
    open_orders_total: int


TradingEvent = CoordinatorTickEvent | ExchangeFillEvent | OrderStatusEvent | PositionRestSnapshotEvent


def event_payload(event: TradingEvent) -> dict[str, Any]:
    return dict(event)