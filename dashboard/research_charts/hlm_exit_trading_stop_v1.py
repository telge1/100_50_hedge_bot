"""E1/E2 — POST /v5/position/trading-stop parameter builder (canonical alignment).

Canonical reference: orders_hlm_dev/.../bybit_order_manager.set_tp_long_order,
set_sl_short_order — vendor uses tpslMode Partial + tpSize/slSize in places;
HLM Master-Plan specifies Full + Market. UNVERIFIED until live test.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from hlm.core.direction.profile import DirectionProfile, LONG_PRIMARY_PROFILE

from .hlm_exit_execution_gate_v1 import assert_exit_exchange_writes_forbidden
from .hlm_instrument_precision_v1 import get_instrument_meta, round_trade_price
from .hlm_order_ownership_v1 import setup_order_link_id

LegKind = Literal["long_tp", "short_tp", "short_sl", "long_sl"]

_ORDER_LINK_TAG_BY_TP_LEG: dict[str, str] = {
    "long_tp": "long-tp",
    "short_tp": "short-tp",
}

DEFAULT_TP_TRIGGER_BY = "LastPrice"
DEFAULT_SL_TRIGGER_BY = "LastPrice"


def _validate_price(symbol: str, price: Decimal) -> tuple[Decimal | None, str | None]:
    meta = get_instrument_meta(symbol, allow_fetch=False) or get_instrument_meta(symbol)
    if meta is None:
        return None, "missing_instrument_meta"
    try:
        rounded = round_trade_price(symbol, price)
    except ValueError as exc:
        return None, str(exc)
    if rounded <= 0:
        return None, "invalid_trigger"
    return rounded, None


def build_full_primary_tp_trading_stop(
    *,
    symbol: str,
    setup_id: str,
    take_profit: Decimal,
    profile: DirectionProfile,
    tp_trigger_by: str = DEFAULT_TP_TRIGGER_BY,
) -> dict[str, Any]:
    """Full primary-position TP Market via trading-stop (no SL mutation on primary leg)."""
    assert_exit_exchange_writes_forbidden()
    sym = symbol.upper()
    leg = profile.initial_tp_exit_leg_key
    price, err = _validate_price(sym, take_profit)
    if err:
        return {"ok": False, "leg": leg, "error": err, "prepare_only": True}
    body = {
        "category": "linear",
        "symbol": sym,
        "positionIdx": profile.primary_position_idx,
        "tpslMode": "Full",
        "takeProfit": format(price, "f"),
        "tpOrderType": "Market",
        "tpTriggerBy": tp_trigger_by,
    }
    link_tag = _ORDER_LINK_TAG_BY_TP_LEG[leg]
    canonical_ref = (
        "BybitOrderManager.set_tp_long_order (Partial mode in OM — EXCHANGE_VERIFICATION_PENDING for Full)"
        if leg == "long_tp"
        else "BybitOrderManager.set_tp_short_order (Partial mode in OM — EXCHANGE_VERIFICATION_PENDING for Full)"
    )
    return {
        "ok": True,
        "leg": leg,
        "prepare_only": True,
        "endpoint": "POST /v5/position/trading-stop",
        "order_link_id": setup_order_link_id(setup_id, link_tag),
        "canonical_om_ref": canonical_ref,
        "body": body,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
        "do_not_set_stop_loss": True,
    }


def build_e1_full_long_tp_trading_stop(
    *,
    symbol: str,
    setup_id: str,
    take_profit: Decimal,
    tp_trigger_by: str = DEFAULT_TP_TRIGGER_BY,
) -> dict[str, Any]:
    """E1 — positionIdx=1, Full Long TP Market (no long SL mutation)."""
    return build_full_primary_tp_trading_stop(
        symbol=symbol,
        setup_id=setup_id,
        take_profit=take_profit,
        profile=LONG_PRIMARY_PROFILE,
        tp_trigger_by=tp_trigger_by,
    )


def build_full_long_sl_trading_stop(
    *,
    symbol: str,
    setup_id: str,
    long_qty: Decimal,
    stop_loss: Decimal,
    sl_trigger_by: str = DEFAULT_SL_TRIGGER_BY,
) -> dict[str, Any]:
    """Hedge long SL on positionIdx=1 (SHORT-primary dynamic BE)."""
    assert_exit_exchange_writes_forbidden()
    sym = symbol.upper()
    if long_qty <= 0:
        return {"ok": False, "leg": "long_sl", "error": "long_size_zero", "skip": True, "prepare_only": True}
    price, err = _validate_price(sym, stop_loss)
    if err:
        return {"ok": False, "leg": "long_sl", "error": err, "prepare_only": True}
    body = {
        "category": "linear",
        "symbol": sym,
        "positionIdx": 1,
        "tpslMode": "Full",
        "stopLoss": format(price, "f"),
        "slOrderType": "Market",
        "slTriggerBy": sl_trigger_by,
    }
    return {
        "ok": True,
        "leg": "long_sl",
        "prepare_only": True,
        "endpoint": "POST /v5/position/trading-stop",
        "order_link_id": setup_order_link_id(setup_id, "long-sl"),
        "canonical_om_ref": "BybitOrderManager.set_sl_long_order",
        "body": body,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
        "do_not_set_long_tp": True,
    }


def build_dynamic_hedge_sl_trading_stop(
    *,
    symbol: str,
    setup_id: str,
    stop_loss: Decimal,
    profile: DirectionProfile,
    long_qty: Decimal,
    short_qty: Decimal,
    sl_trigger_by: str = DEFAULT_SL_TRIGGER_BY,
) -> dict[str, Any]:
    leg = profile.dynamic_hedge_sl_exit_leg_key
    if leg == "short_sl":
        return build_e2_full_short_sl_trading_stop(
            symbol=symbol,
            setup_id=setup_id,
            short_qty=short_qty,
            stop_loss=stop_loss,
            sl_trigger_by=sl_trigger_by,
        )
    return build_full_long_sl_trading_stop(
        symbol=symbol,
        setup_id=setup_id,
        long_qty=long_qty,
        stop_loss=stop_loss,
        sl_trigger_by=sl_trigger_by,
    )


def build_dynamic_primary_tp_trading_stop(
    *,
    symbol: str,
    setup_id: str,
    take_profit: Decimal,
    profile: DirectionProfile,
    tp_trigger_by: str = DEFAULT_TP_TRIGGER_BY,
) -> dict[str, Any]:
    leg = profile.dynamic_primary_tp_exit_leg_key
    if leg == "long_tp":
        return build_e1_full_long_tp_trading_stop(
            symbol=symbol, setup_id=setup_id, take_profit=take_profit, tp_trigger_by=tp_trigger_by
        )
    return build_full_primary_tp_trading_stop(
        symbol=symbol,
        setup_id=setup_id,
        take_profit=take_profit,
        profile=profile,
        tp_trigger_by=tp_trigger_by,
    )


def build_e2_full_short_sl_trading_stop(
    *,
    symbol: str,
    setup_id: str,
    short_qty: Decimal,
    stop_loss: Decimal,
    sl_trigger_by: str = DEFAULT_SL_TRIGGER_BY,
) -> dict[str, Any]:
    """E2 — positionIdx=2; skip if short size zero."""
    assert_exit_exchange_writes_forbidden()
    sym = symbol.upper()
    if short_qty <= 0:
        return {"ok": False, "leg": "short_sl", "error": "short_size_zero", "skip": True, "prepare_only": True}
    price, err = _validate_price(sym, stop_loss)
    if err:
        return {"ok": False, "leg": "short_sl", "error": err, "prepare_only": True}
    body = {
        "category": "linear",
        "symbol": sym,
        "positionIdx": 2,
        "tpslMode": "Full",
        "stopLoss": format(price, "f"),
        "slOrderType": "Market",
        "slTriggerBy": sl_trigger_by,
    }
    return {
        "ok": True,
        "leg": "short_sl",
        "prepare_only": True,
        "endpoint": "POST /v5/position/trading-stop",
        "order_link_id": setup_order_link_id(setup_id, "short-sl"),
        "canonical_om_ref": "BybitOrderManager.set_sl_short_order",
        "body": body,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
        "do_not_set_short_tp": True,
    }


def parameter_matrix() -> list[dict[str, Any]]:
    return [
        {
            "phase": "E1",
            "endpoint": "POST /v5/position/trading-stop",
            "fields": ["category", "symbol", "positionIdx=1", "tpslMode=Full", "takeProfit", "tpOrderType=Market", "tpTriggerBy"],
        },
        {
            "phase": "E2",
            "endpoint": "POST /v5/position/trading-stop",
            "fields": ["category", "symbol", "positionIdx=2", "tpslMode=Full", "stopLoss", "slOrderType=Market", "slTriggerBy"],
        },
    ]