"""Pure payload builders (no HTTP) for tests and lab parity."""

from __future__ import annotations

import json
from typing import Any

from .canonical import OrderPayload


def long_limit_gtc(
    *,
    symbol: str,
    qty: float,
    price: float,
    position_idx: int = 1,
    order_link_id: str | None = None,
) -> dict[str, Any]:
    p = OrderPayload(
        category="linear",
        symbol=symbol.upper(),
        side="Buy",
        order_type="Limit",
        qty=qty,
        price=price,
        position_idx=position_idx,
        order_link_id=order_link_id,
        time_in_force="GTC",
    )
    return json.loads(p.to_json())


def short_limit_gtc(
    *,
    symbol: str,
    qty: float,
    price: float,
    position_idx: int = 2,
    order_link_id: str | None = None,
) -> dict[str, Any]:
    p = OrderPayload(
        category="linear",
        symbol=symbol.upper(),
        side="Sell",
        order_type="Limit",
        qty=qty,
        price=price,
        position_idx=position_idx,
        order_link_id=order_link_id,
        time_in_force="GTC",
    )
    return json.loads(p.to_json())


def long_stop_market_conditional(
    *,
    symbol: str,
    qty: float,
    trigger_price: float,
    position_idx: int = 1,
    trigger_direction: int = 1,
    trigger_by: str = "LastPrice",
    order_link_id: str | None = None,
) -> dict[str, Any]:
    p = OrderPayload(
        category="linear",
        symbol=symbol.upper(),
        side="Buy",
        order_type="Market",
        qty=qty,
        position_idx=position_idx,
        trigger_price=trigger_price,
        trigger_direction=trigger_direction,
        trigger_by=trigger_by,
        order_link_id=order_link_id,
        reduce_only=False,
        close_on_trigger=False,
    )
    body = json.loads(p.to_json())
    body["timeInForce"] = "IOC"
    return body


def short_close_buy_stop_market_conditional(
    *,
    symbol: str,
    qty: float,
    trigger_price: float,
    position_idx: int = 2,
    trigger_direction: int = 1,
    trigger_by: str = "LastPrice",
    order_link_id: str | None = None,
) -> dict[str, Any]:
    """Buy stop market — reduce-only close of short hedge (rising trigger)."""
    p = OrderPayload(
        category="linear",
        symbol=symbol.upper(),
        side="Buy",
        order_type="Market",
        qty=qty,
        position_idx=position_idx,
        trigger_price=trigger_price,
        trigger_direction=trigger_direction,
        trigger_by=trigger_by,
        order_link_id=order_link_id,
        reduce_only=True,
        close_on_trigger=True,
    )
    body = json.loads(p.to_json())
    body["timeInForce"] = "IOC"
    return body


def long_close_sell_stop_market_conditional(
    *,
    symbol: str,
    qty: float,
    trigger_price: float,
    position_idx: int = 1,
    trigger_direction: int = 2,
    trigger_by: str = "LastPrice",
    order_link_id: str | None = None,
) -> dict[str, Any]:
    """Sell stop market — reduce-only close of long hedge (falling trigger)."""
    p = OrderPayload(
        category="linear",
        symbol=symbol.upper(),
        side="Sell",
        order_type="Market",
        qty=qty,
        position_idx=position_idx,
        trigger_price=trigger_price,
        trigger_direction=trigger_direction,
        trigger_by=trigger_by,
        order_link_id=order_link_id,
        reduce_only=True,
        close_on_trigger=True,
    )
    body = json.loads(p.to_json())
    body["timeInForce"] = "IOC"
    return body


def short_stop_market_conditional(
    *,
    symbol: str,
    qty: float,
    trigger_price: float,
    position_idx: int = 2,
    trigger_direction: int = 2,
    trigger_by: str = "LastPrice",
    order_link_id: str | None = None,
) -> dict[str, Any]:
    p = OrderPayload(
        category="linear",
        symbol=symbol.upper(),
        side="Sell",
        order_type="Market",
        qty=qty,
        position_idx=position_idx,
        trigger_price=trigger_price,
        trigger_direction=trigger_direction,
        trigger_by=trigger_by,
        order_link_id=order_link_id,
        reduce_only=False,
        close_on_trigger=False,
    )
    body = json.loads(p.to_json())
    body["timeInForce"] = "IOC"
    return body


def amend_order_body(
    *,
    symbol: str,
    order_id: str,
    price: str | None = None,
    qty: str | None = None,
    trigger_price: str | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {"category": "linear", "symbol": symbol.upper(), "orderId": order_id}
    if price is not None:
        body["price"] = price
    if qty is not None:
        body["qty"] = qty
    if trigger_price is not None:
        body["triggerPrice"] = trigger_price
    return body


def cancel_order_body(*, symbol: str, order_id: str) -> dict[str, Any]:
    return {"category": "linear", "symbol": symbol.upper(), "orderId": order_id}