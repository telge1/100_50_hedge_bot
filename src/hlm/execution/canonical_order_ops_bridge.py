"""HLM ↔ order_engine.CentralOrderOperations (same transport as Order Lab)."""

from __future__ import annotations

from typing import Any

from order_engine.operations_v1 import CentralOrderOperations
from order_engine.result import ExchangeCallResult

from hlm.safety.real_execution_gate import real_execution_armed

from .exchange_error_sanitize import sanitize_exchange_error as sanitize_exchange_error_v2
from .execution_runtime_ports import execution_runtime_ports


def central_ops_for_order_manager(om: Any) -> CentralOrderOperations:
    return CentralOrderOperations(om, dry_run=not real_execution_armed())


def _f(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def dispatch_prepared_order(
    ops: CentralOrderOperations,
    *,
    prep: dict[str, Any],
    symbol: str,
    order_link_id: str,
) -> ExchangeCallResult:
    """Route HLM prepare body to the same CentralOrderOperations entry as Order Lab."""
    body = dict(prep.get("body") or {})
    sym = symbol.upper()
    side = str(body.get("side") or "Buy")
    order_type = str(body.get("orderType") or "Market")
    qty = _f(body.get("qty"))
    position_idx = int(body.get("positionIdx") or body.get("position_idx") or (2 if side == "Sell" else 1))
    trigger_px = body.get("triggerPrice") or body.get("trigger_price")
    trig_dir = body.get("triggerDirection") or body.get("trigger_direction")
    trigger_by = str(body.get("triggerBy") or body.get("trigger_by") or "LastPrice")
    reduce_only = bool(body.get("reduceOnly"))

    if trigger_px is not None:
        if side == "Sell" and position_idx == 2:
            return ops.short_stop_market_conditional(
                symbol=sym,
                qty=qty,
                trigger_price=_f(trigger_px),
                position_idx=position_idx,
                trigger_direction=int(trig_dir) if trig_dir is not None else 2,
                trigger_by=trigger_by,
                order_link_id=order_link_id or None,
            )
        if side == "Buy" and position_idx == 2 and reduce_only:
            return ops.short_close_buy_stop_market_conditional(
                symbol=sym,
                qty=qty,
                trigger_price=_f(trigger_px),
                position_idx=position_idx,
                trigger_direction=int(trig_dir) if trig_dir is not None else 1,
                trigger_by=trigger_by,
                order_link_id=order_link_id or None,
            )
        if side == "Sell" and position_idx == 1 and reduce_only:
            return ops.long_close_sell_stop_market_conditional(
                symbol=sym,
                qty=qty,
                trigger_price=_f(trigger_px),
                position_idx=position_idx,
                trigger_direction=int(trig_dir) if trig_dir is not None else 2,
                trigger_by=trigger_by,
                order_link_id=order_link_id or None,
            )
        if side == "Buy" and position_idx == 1:
            return ops.long_stop_market_conditional(
                symbol=sym,
                qty=qty,
                trigger_price=_f(trigger_px),
                position_idx=position_idx,
                trigger_direction=int(trig_dir) if trig_dir is not None else 1,
                trigger_by=trigger_by,
                order_link_id=order_link_id or None,
            )

    if order_type.lower() == "market":
        if reduce_only:
            return ops.reduce_only_market_close(
                symbol=sym,
                side=side,
                qty=qty,
                position_idx=position_idx,
                order_link_id=order_link_id or None,
            )
        if side == "Buy":
            return ops.long_market_open(
                symbol=sym,
                qty=qty,
                position_idx=position_idx,
                order_link_id=order_link_id or None,
            )
        return ops.short_market_open(
            symbol=sym,
            qty=qty,
            position_idx=position_idx,
            order_link_id=order_link_id or None,
        )

    price = _f(body.get("price") or body.get("limit_price"))
    if side == "Buy":
        return ops.long_limit_gtc(
            symbol=sym,
            qty=qty,
            price=price,
            position_idx=position_idx,
            order_link_id=order_link_id or None,
        )
    return ops.short_limit_gtc(
        symbol=sym,
        qty=qty,
        price=price,
        position_idx=position_idx,
        order_link_id=order_link_id or None,
    )


def dispatch_trading_stop_prep(
    ops: CentralOrderOperations,
    *,
    prep: dict[str, Any],
    symbol: str,
) -> ExchangeCallResult:
    place = prep.get("replace_plan") if isinstance(prep.get("replace_plan"), dict) else prep
    body = dict((place or {}).get("body") or {})
    sym = symbol.upper()
    idx = int(body.get("positionIdx") or 1)
    mode = str(body.get("tpslMode") or "Full")
    trig = str(body.get("tpTriggerBy") or body.get("slTriggerBy") or "LastPrice")

    if mode == "Full":
        return ops.set_full_tp_sl(
            symbol=sym,
            position_idx=idx,
            take_profit=body.get("takeProfit"),
            stop_loss=body.get("stopLoss"),
            trigger_by=trig,
        )

    qty = _f(body.get("tpSize") or body.get("slSize") or body.get("qty"))
    if body.get("takeProfit") is not None and idx == 2:
        tp_lim = body.get("tpLimitPrice")
        if str(body.get("tpOrderType") or "").lower() == "limit" or tp_lim not in (None, ""):
            return ops.set_short_take_profit_limit_partial(
                symbol=sym,
                position_idx=idx,
                qty=qty,
                tp_price=_f(body.get("takeProfit")),
                tp_limit_price=_f(tp_lim or body.get("takeProfit")),
                trigger_by=trig,
            )
        return ops.set_short_take_profit_partial(
            symbol=sym,
            position_idx=idx,
            qty=qty,
            tp_price=_f(body.get("takeProfit")),
            trigger_by=trig,
        )
    if body.get("stopLoss") is not None and idx == 2:
        return ops.set_short_stop_loss_partial(
            symbol=sym,
            position_idx=idx,
            qty=qty,
            sl_price=_f(body.get("stopLoss")),
            trigger_by=trig,
        )
    if body.get("takeProfit") is not None and idx == 1:
        tp_lim = body.get("tpLimitPrice")
        if str(body.get("tpOrderType") or "").lower() == "limit" or tp_lim not in (None, ""):
            return ops.set_long_take_profit_limit_partial(
                symbol=sym,
                position_idx=idx,
                qty=qty,
                tp_price=_f(body.get("takeProfit")),
                tp_limit_price=_f(tp_lim or body.get("takeProfit")),
                trigger_by=trig,
            )
        return ops.set_long_take_profit_partial(
            symbol=sym,
            position_idx=idx,
            qty=qty,
            tp_price=_f(body.get("takeProfit")),
            trigger_by=trig,
        )
    if body.get("stopLoss") is not None and idx == 1:
        return ops.set_long_stop_loss_partial(
            symbol=sym,
            position_idx=idx,
            qty=qty,
            sl_price=_f(body.get("stopLoss")),
            trigger_by=trig,
        )

    return ops.set_full_tp_sl(
        symbol=sym,
        position_idx=idx,
        take_profit=body.get("takeProfit"),
        stop_loss=body.get("stopLoss"),
        trigger_by=trig,
    )


def exchange_error_from_result(result: ExchangeCallResult) -> dict[str, Any] | None:
    if result.exchange_success:
        return None
    err = {
        "retCode": result.ret_code,
        "retMsg": result.ret_msg,
        "error": result.error,
    }
    sanitize = execution_runtime_ports().sanitize_exchange_error or sanitize_exchange_error_v2
    shaped = sanitize(err)
    if shaped:
        return shaped
    return {"message": str(result.error or result.ret_msg or "exchange_failed")[:200]}