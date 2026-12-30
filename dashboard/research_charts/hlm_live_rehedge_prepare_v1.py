"""Prepare automatic Re-Hedge conditional sell stop market (POST /v5/order/create)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_central_order_engine_v1 import build_short_stop_market_conditional, central_engine_metadata
from .hlm_live_order_link_v1 import hedge_line_order_link_id, preparation_idempotency_key
from .hlm_live_rehedge_gate_v1 import RE_HEDGE_ACTION


def prepare_automatic_rehedge(
    *,
    symbol: str,
    live_setup_id: str,
    live_line_ref: str,
    revision: int,
    trigger_price: str,
    trigger_direction: str,
    qty: Decimal,
    generation: int,
) -> dict[str, Any]:
    sym = symbol.upper()
    if qty <= 0:
        return {"ok": False, "error": "qty_zero", "action": RE_HEDGE_ACTION}
    trig_dir = 2 if str(trigger_direction or "down").lower() == "down" else 1
    gen = max(1, int(generation))
    link = hedge_line_order_link_id(
        live_setup_id,
        live_line_ref,
        generation=gen,
        hedge_action=RE_HEDGE_ACTION,
    )
    body = build_short_stop_market_conditional(
        symbol=sym,
        qty=qty,
        trigger_price=Decimal(str(trigger_price)),
        trigger_direction=trig_dir,
        trigger_by="LastPrice",
        order_link_id=link,
        position_idx=2,
    )
    body["qty"] = format(qty, "f")
    body["triggerPrice"] = trigger_price
    meta = central_engine_metadata()
    return {
        "ok": True,
        "prepare_only": False,
        "action": RE_HEDGE_ACTION,
        "kind": "conditional_sell_stop_market",
        "endpoint": "POST /v5/order/create",
        "live_line_ref": live_line_ref,
        "order_link_id": link,
        "idempotency_key": preparation_idempotency_key(
            live_setup_id=live_setup_id,
            live_line_ref=live_line_ref,
            revision=revision,
            generation=gen,
        ),
        "body": body,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
        "canonical_om_ref": "CentralOrderOperations.short_stop_market_conditional",
        "central_order_engine": meta,
    }