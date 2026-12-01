"""Phase E — exit order kwargs for canonical adapter (prepare only, no submit)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

LegKind = Literal["long_tp", "short_sl"]


def _f(x: Decimal | float | str) -> float:
    return float(x)


def prepare_full_long_tp_market(
    *,
    symbol: str,
    setup_id: str,
    qty: Decimal,
    trigger_price: Decimal,
    position_idx: int = 1,
) -> dict[str, Any]:
    """Full Long TP Market — shape aligned with MLB adapter + Bybit v5 stop market."""
    return {
        "prepare_only": True,
        "leg": "long_tp",
        "symbol": symbol.upper(),
        "setup_id": setup_id,
        "order_link_id": f"hlm-setup:{setup_id}:long-tp",
        "category": "linear",
        "side": "Sell",
        "position_idx": position_idx,
        "order_type": "Market",
        "reduce_only": True,
        "close_on_trigger": False,
        "trigger_direction": 1,
        "trigger_price": _f(trigger_price),
        "qty": _f(qty),
        "tpsl_mode": "Full",
        "tp_order_type": "Market",
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
    }


def prepare_full_short_sl_market(
    *,
    symbol: str,
    setup_id: str,
    qty: Decimal,
    trigger_price: Decimal,
    position_idx: int = 2,
) -> dict[str, Any]:
    return {
        "prepare_only": True,
        "leg": "short_sl",
        "symbol": symbol.upper(),
        "setup_id": setup_id,
        "order_link_id": f"hlm-setup:{setup_id}:short-sl",
        "category": "linear",
        "side": "Buy",
        "position_idx": position_idx,
        "order_type": "Market",
        "reduce_only": True,
        "close_on_trigger": False,
        "trigger_direction": 2,
        "trigger_price": _f(trigger_price),
        "qty": _f(qty),
        "sl_order_type": "Market",
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
    }


def prepare_cancel_replace(
    *,
    leg: LegKind,
    symbol: str,
    setup_id: str,
    existing_order_id: str | None,
    new_trigger_price: Decimal,
    qty: Decimal,
) -> dict[str, Any]:
    return {
        "prepare_only": True,
        "action": "cancel_and_replace",
        "leg": leg,
        "symbol": symbol.upper(),
        "setup_id": setup_id,
        "cancel_order_id": existing_order_id,
        "await_cancel_ack": True,
        "fill_race_reconcile": True,
        "place": (
            prepare_full_long_tp_market(symbol=symbol, setup_id=setup_id, qty=qty, trigger_price=new_trigger_price)
            if leg == "long_tp"
            else prepare_full_short_sl_market(symbol=symbol, setup_id=setup_id, qty=qty, trigger_price=new_trigger_price)
        ),
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
    }