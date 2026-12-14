"""Route typed CreateOrderRequest to CentralOrderOperations (parity with legacy bridge)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .models import AmendOrderRequest, CancelOrderRequest, CreateOrderRequest, OrderType, TradingStopRequest

if TYPE_CHECKING:
    from order_engine.operations_v1 import CentralOrderOperations
    from order_engine.result import ExchangeCallResult


def _qty_float(qty: str) -> float:
    return float(qty)


def dispatch_create_via_canonical_ops(
    ops: CentralOrderOperations,
    request: CreateOrderRequest,
) -> ExchangeCallResult:
    """Same routing rules as ``hlm_central_order_ops_bridge_v1.dispatch_prepared_order``."""
    sym = request.symbol.upper()
    side = request.side
    order_type = request.order_type
    qty = _qty_float(request.qty)
    position_idx = int(request.position_idx)
    trigger_px = request.trigger_price
    trig_dir = request.trigger_direction
    trigger_by = request.trigger_by
    reduce_only = request.reduce_only
    link = request.order_link_id or None

    if trigger_px is not None:
        trig = int(trig_dir) if trig_dir is not None else 1
        if side == "Sell" and position_idx == 2:
            return ops.short_stop_market_conditional(
                symbol=sym,
                qty=qty,
                trigger_price=_qty_float(trigger_px),
                position_idx=position_idx,
                trigger_direction=trig,
                trigger_by=trigger_by,
                order_link_id=link,
            )
        if side == "Buy" and position_idx == 2 and reduce_only:
            return ops.short_close_buy_stop_market_conditional(
                symbol=sym,
                qty=qty,
                trigger_price=_qty_float(trigger_px),
                position_idx=position_idx,
                trigger_direction=trig,
                trigger_by=trigger_by,
                order_link_id=link,
            )
        if side == "Buy" and position_idx == 1:
            return ops.long_stop_market_conditional(
                symbol=sym,
                qty=qty,
                trigger_price=_qty_float(trigger_px),
                position_idx=position_idx,
                trigger_direction=trig,
                trigger_by=trigger_by,
                order_link_id=link,
            )

    if order_type == OrderType.MARKET:
        if reduce_only:
            return ops.reduce_only_market_close(
                symbol=sym,
                side=side,
                qty=qty,
                position_idx=position_idx,
                order_link_id=link,
            )
        if side == "Buy":
            return ops.long_market_open(
                symbol=sym,
                qty=qty,
                position_idx=position_idx,
                order_link_id=link,
            )
        return ops.short_market_open(
            symbol=sym,
            qty=qty,
            position_idx=position_idx,
            order_link_id=link,
        )

    price = _qty_float(request.price or "0")
    if side == "Buy":
        return ops.long_limit_gtc(
            symbol=sym,
            qty=qty,
            price=price,
            position_idx=position_idx,
            order_link_id=link,
        )
    return ops.short_limit_gtc(
        symbol=sym,
        qty=qty,
        price=price,
        position_idx=position_idx,
        order_link_id=link,
    )


def dispatch_amend_via_canonical_ops(
    ops: CentralOrderOperations,
    request: AmendOrderRequest,
) -> ExchangeCallResult:
    if not str(request.order_id or "").strip():
        from order_engine.result import ExchangeCallResult

        return ExchangeCallResult(
            ok=False,
            exchange_success=False,
            endpoint="/v5/order/amend",
            canonical_function="dispatch_amend_via_canonical_ops",
            error="missing_order_id",
            ret_msg="amend_requires_order_id",
        )
    return ops.amend_order(
        symbol=request.symbol.upper(),
        order_id=str(request.order_id),
        price=request.price,
        qty=request.qty,
        trigger_price=request.trigger_price,
    )


def dispatch_trading_stop_via_canonical_ops(
    ops: CentralOrderOperations,
    request: TradingStopRequest,
) -> ExchangeCallResult:
    return ops.set_full_tp_sl(
        symbol=request.symbol.upper(),
        position_idx=int(request.position_idx),
        take_profit=request.take_profit,
        stop_loss=request.stop_loss,
    )


def dispatch_cancel_via_canonical_ops(
    ops: CentralOrderOperations,
    request: CancelOrderRequest,
) -> ExchangeCallResult:
    if not str(request.order_id or "").strip():
        from order_engine.result import ExchangeCallResult

        return ExchangeCallResult(
            ok=False,
            exchange_success=False,
            endpoint="/v5/order/cancel",
            canonical_function="dispatch_cancel_via_canonical_ops",
            error="missing_order_id",
            ret_msg="cancel_requires_order_id",
        )
    return ops.cancel_order(symbol=request.symbol.upper(), order_id=str(request.order_id))


def create_request_to_legacy_prep(request: CreateOrderRequest) -> dict[str, Any]:
    """Build legacy prepare dict for equivalence tests against ``dispatch_prepared_order``."""
    body: dict[str, Any] = {
        "side": request.side,
        "orderType": request.order_type.value,
        "qty": request.qty,
        "positionIdx": request.position_idx,
        "reduceOnly": request.reduce_only,
    }
    if request.price is not None:
        body["price"] = request.price
    if request.trigger_price is not None:
        body["triggerPrice"] = request.trigger_price
    if request.trigger_direction is not None:
        body["triggerDirection"] = request.trigger_direction
    body["triggerBy"] = request.trigger_by
    return {
        "ok": True,
        "body": body,
        "order_link_id": request.order_link_id or "",
    }