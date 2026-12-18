"""HLM ↔ central order_engine bridge (lab-verified payloads, prepare-only)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from order_engine.payload_builders import long_stop_market_conditional, short_stop_market_conditional

# Lab checkpoint references (REAL-verified Short Stop Market = Action C)
LAB_ORDER_CHECKPOINT = "08db317"
ORDER_ENGINE_CHECKPOINT = "e5640527"
CANONICAL_OP = "operations_v1.short_stop_market_conditional"


def build_short_stop_market_conditional(
    *,
    symbol: str,
    qty: Decimal | float,
    trigger_price: Decimal | float,
    trigger_direction: int,
    trigger_by: str = "LastPrice",
    order_link_id: str | None = None,
    position_idx: int = 2,
) -> dict[str, Any]:
    """Initial/re-hedge conditional — must match Order Lab Action C audit."""
    body = short_stop_market_conditional(
        symbol=symbol.upper(),
        qty=float(qty),
        trigger_price=float(trigger_price),
        position_idx=position_idx,
        trigger_direction=trigger_direction,
        trigger_by=trigger_by,
        order_link_id=order_link_id,
    )
    body["qty"] = format(Decimal(str(qty)), "f")
    if order_link_id:
        body["orderLinkId"] = order_link_id
    trigger_s = format(Decimal(str(trigger_price)), "f")
    body["triggerPrice"] = trigger_s
    return body


def build_long_stop_market_conditional(
    *,
    symbol: str,
    qty: Decimal | float,
    trigger_price: Decimal | float,
    trigger_direction: int,
    trigger_by: str = "LastPrice",
    order_link_id: str | None = None,
    position_idx: int = 1,
) -> dict[str, Any]:
    """Initial LONG hedge for SHORT-primary (buy stop, idx=1)."""
    body = long_stop_market_conditional(
        symbol=symbol.upper(),
        qty=float(qty),
        trigger_price=float(trigger_price),
        position_idx=position_idx,
        trigger_direction=trigger_direction,
        trigger_by=trigger_by,
        order_link_id=order_link_id,
    )
    body["qty"] = format(Decimal(str(qty)), "f")
    if order_link_id:
        body["orderLinkId"] = order_link_id
    trigger_s = format(Decimal(str(trigger_price)), "f")
    body["triggerPrice"] = trigger_s
    return body


def central_engine_metadata() -> dict[str, str]:
    return {
        "canonical_op": CANONICAL_OP,
        "lab_checkpoint": LAB_ORDER_CHECKPOINT,
        "order_engine_checkpoint": ORDER_ENGINE_CHECKPOINT,
        "verified_lab_action": "C_short_stop_market",
    }