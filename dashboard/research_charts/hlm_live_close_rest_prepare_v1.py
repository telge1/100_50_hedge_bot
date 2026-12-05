"""Prepare automatic Close Rest conditional (POST /v5/order/create)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from order_engine.payload_builders import short_close_buy_stop_market_conditional

from .hlm_central_order_engine_v1 import central_engine_metadata
from .hlm_live_close_rest_gate_v1 import CLOSE_REST_HEDGE_ACTION
from .hlm_live_order_link_v1 import hedge_line_order_link_id, preparation_idempotency_key


def prepare_automatic_close_rest(
    *,
    symbol: str,
    live_setup_id: str,
    live_line_ref: str,
    revision: int,
    trigger_price: str,
    qty: Decimal,
) -> dict[str, Any]:
    sym = symbol.upper()
    if qty <= 0:
        return {"ok": False, "error": "qty_zero", "action": CLOSE_REST_HEDGE_ACTION}
    body = short_close_buy_stop_market_conditional(
        symbol=sym,
        qty=float(qty),
        trigger_price=float(trigger_price),
        position_idx=2,
        trigger_direction=1,
        trigger_by="LastPrice",
        order_link_id=hedge_line_order_link_id(
            live_setup_id,
            live_line_ref,
            hedge_action=CLOSE_REST_HEDGE_ACTION,
        ),
    )
    body["qty"] = format(qty, "f")
    body["triggerPrice"] = trigger_price
    meta = central_engine_metadata()
    return {
        "ok": True,
        "prepare_only": False,
        "action": CLOSE_REST_HEDGE_ACTION,
        "kind": "conditional_buy_stop_market_close",
        "endpoint": "POST /v5/order/create",
        "live_line_ref": live_line_ref,
        "order_link_id": body.get("orderLinkId"),
        "idempotency_key": preparation_idempotency_key(
            live_setup_id=live_setup_id,
            live_line_ref=live_line_ref,
            revision=revision,
        ),
        "body": body,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
        "canonical_om_ref": "CentralOrderOperations.short_close_buy_stop_market_conditional",
        "central_order_engine": meta,
    }