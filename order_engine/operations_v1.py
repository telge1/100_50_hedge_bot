from __future__ import annotations

from .payload_builders import long_close_sell_stop_market_conditional

import json
import time
from typing import Any

from .amend_v1 import amend_order
from .canonical import BybitOrderManager, OrderPayload
from .payload_builders import (
    cancel_order_body,
    long_limit_gtc,
    long_stop_market_conditional,
    short_close_buy_stop_market_conditional,
    short_limit_gtc,
    short_stop_market_conditional,
)
from .result import ExchangeCallResult, dry_run_result, from_bybit_post


class CentralOrderOperations:
    """Strategy-free facade over canonical BybitOrderManager."""

    def __init__(self, om: BybitOrderManager, *, dry_run: bool = True) -> None:
        self.om = om
        self.dry_run = dry_run

    def long_limit_gtc(self, **kwargs: Any) -> ExchangeCallResult:
        body = long_limit_gtc(**kwargs)
        fn = "BybitOrderManager.place_limit_order → OrderPayload.to_json → _post"
        if self.dry_run:
            return dry_run_result(endpoint="/v5/order/create", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        payload = OrderPayload(
            category=body["category"],
            symbol=body["symbol"],
            side=body["side"],
            order_type="Limit",
            qty=float(body["qty"]),
            price=float(body["price"]),
            position_idx=int(body["positionIdx"]),
            order_link_id=body.get("orderLinkId"),
            time_in_force="GTC",
        )
        raw = self.om.place_limit_order(payload)
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/order/create",
            canonical_function=fn,
            request_body=body,
            request_json=payload.to_json(),
            t0=t0,
            om=self.om,
        )

    def long_market_open(self, **kwargs: Any) -> ExchangeCallResult:
        fn = "BybitOrderManager.place_market_order"
        if self.dry_run:
            body = {
                "category": "linear",
                "symbol": kwargs["symbol"].upper(),
                "side": "Buy",
                "orderType": "Market",
                "qty": str(kwargs["qty"]),
                "positionIdx": kwargs.get("position_idx", 1),
                "timeInForce": "IOC",
            }
            if kwargs.get("order_link_id"):
                body["orderLinkId"] = kwargs["order_link_id"]
            return dry_run_result(endpoint="/v5/order/create", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        body = {
            "category": "linear",
            "symbol": kwargs["symbol"].upper(),
            "side": "Buy",
            "orderType": "Market",
            "qty": str(kwargs["qty"]),
            "positionIdx": int(kwargs.get("position_idx", 1)),
            "timeInForce": "IOC",
        }
        if kwargs.get("order_link_id"):
            body["orderLinkId"] = kwargs["order_link_id"]
        raw = self.om.place_market_order(
            symbol=kwargs["symbol"],
            side="Buy",
            qty=float(kwargs["qty"]),
            price=None,
            position_idx=int(kwargs.get("position_idx", 1)),
            order_link_id=kwargs.get("order_link_id"),
        )
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/order/create",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def short_stop_market_conditional(self, **kwargs: Any) -> ExchangeCallResult:
        body = short_stop_market_conditional(**kwargs)
        fn = "BybitOrderManager._post /v5/order/create (conditional stop market)"
        if self.dry_run:
            return dry_run_result(endpoint="/v5/order/create", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        raw = self.om._post("/v5/order/create", json.dumps(body))
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/order/create",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def short_close_buy_stop_market_conditional(self, **kwargs: Any) -> ExchangeCallResult:
        body = short_close_buy_stop_market_conditional(**kwargs)
        fn = "BybitOrderManager._post /v5/order/create (short close buy stop market)"
        if self.dry_run:
            return dry_run_result(endpoint="/v5/order/create", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        raw = self.om._post("/v5/order/create", json.dumps(body))
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/order/create",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def long_close_sell_stop_market_conditional(self, **kwargs: Any) -> ExchangeCallResult:
        body = long_close_sell_stop_market_conditional(**kwargs)
        fn = "BybitOrderManager._post /v5/order/create (long close sell stop market)"
        if self.dry_run:
            return dry_run_result(endpoint="/v5/order/create", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        raw = self.om._post("/v5/order/create", json.dumps(body))
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/order/create",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def reduce_only_market_close(self, **kwargs: Any) -> ExchangeCallResult:
        fn = "BybitOrderManager.place_reduce_market_order"
        sym = kwargs["symbol"]
        side = kwargs["side"]
        if self.dry_run:
            body = {
                "category": "linear",
                "symbol": sym.upper(),
                "side": side,
                "orderType": "Market",
                "qty": str(kwargs["qty"]),
                "positionIdx": kwargs.get("position_idx", 1),
                "reduceOnly": True,
                "timeInForce": "IOC",
            }
            if kwargs.get("order_link_id"):
                body["orderLinkId"] = kwargs["order_link_id"]
            return dry_run_result(endpoint="/v5/order/create", canonical_function=fn, request_body=body)
        body = {
            "category": "linear",
            "symbol": sym.upper(),
            "side": side,
            "orderType": "Market",
            "qty": str(kwargs["qty"]),
            "positionIdx": int(kwargs.get("position_idx", 1)),
            "reduceOnly": True,
            "timeInForce": "IOC",
        }
        if kwargs.get("order_link_id"):
            body["orderLinkId"] = kwargs["order_link_id"]
        t0 = time.perf_counter()
        raw = self.om.place_reduce_market_order(
            symbol=sym,
            side=side,
            qty=float(kwargs["qty"]),
            position_idx=int(kwargs.get("position_idx", 1)),
            order_link_id=kwargs.get("order_link_id"),
        )
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/order/create",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def set_full_tp_sl(self, **kwargs: Any) -> ExchangeCallResult:
        fn = "BybitOrderManager.set_full_position_trading_stop"
        body = {
            "category": "linear",
            "symbol": kwargs["symbol"].upper(),
            "positionIdx": kwargs.get("position_idx", 1),
            "tpslMode": "Full",
        }
        tp = kwargs.get("take_profit")
        sl = kwargs.get("stop_loss")
        if tp is not None and tp != "":
            body["takeProfit"] = str(tp)
        if sl is not None and sl != "":
            body["stopLoss"] = str(sl)
        if self.dry_run:
            return dry_run_result(endpoint="/v5/position/trading-stop", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        raw = self.om.set_full_position_trading_stop(
            symbol=kwargs["symbol"],
            position_idx=int(kwargs.get("position_idx", 1)),
            take_profit=kwargs.get("take_profit"),
            stop_loss=kwargs.get("stop_loss"),
            trigger_by=str(kwargs.get("trigger_by") or "LastPrice"),
        )
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/position/trading-stop",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def cancel_order(self, *, symbol: str, order_id: str) -> ExchangeCallResult:
        body = cancel_order_body(symbol=symbol, order_id=order_id)
        fn = "BybitOrderManager.cancel_order"
        if self.dry_run:
            return dry_run_result(endpoint="/v5/order/cancel", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        ok = self.om.cancel_order(order_id, symbol=symbol)
        raw = {"retCode": 0 if ok else 1, "retMsg": None if ok else "cancel_failed"}
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/order/cancel",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def amend_order(self, **kwargs: Any) -> ExchangeCallResult:
        return amend_order(self.om, dry_run=self.dry_run, **kwargs)

    def set_short_stop_loss_partial(self, **kwargs: Any) -> ExchangeCallResult:
        fn = "BybitOrderManager.set_short_stop_loss"
        body = {
            "category": "linear",
            "symbol": kwargs["symbol"].upper(),
            "positionIdx": kwargs.get("position_idx", 2),
            "tpslMode": "Partial",
            "stopLoss": str(kwargs.get("sl_price")),
            "slSize": str(kwargs.get("qty")),
            "slTriggerBy": kwargs.get("trigger_by") or "MarkPrice",
        }
        if self.dry_run:
            return dry_run_result(endpoint="/v5/position/trading-stop", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        raw = self.om.set_short_stop_loss(
            symbol=kwargs["symbol"],
            sl_price=float(kwargs["sl_price"]),
            position_size=float(kwargs["qty"]),
            position_idx=int(kwargs.get("position_idx", 2)),
            trigger_by=str(kwargs.get("trigger_by") or "MarkPrice"),
        )
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/position/trading-stop",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def set_short_take_profit_partial(self, **kwargs: Any) -> ExchangeCallResult:
        fn = "BybitOrderManager.set_short_take_profit"
        px = kwargs.get("tp_price")
        body = {
            "category": "linear",
            "symbol": kwargs["symbol"].upper(),
            "positionIdx": kwargs.get("position_idx", 2),
            "tpslMode": "Partial",
            "takeProfit": str(px),
            "tpSize": str(kwargs.get("qty")),
            "tpTriggerBy": kwargs.get("trigger_by") or "LastPrice",
            "tpOrderType": "Market",
        }
        if self.dry_run:
            return dry_run_result(endpoint="/v5/position/trading-stop", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        raw = self.om.set_short_take_profit(
            symbol=kwargs["symbol"],
            tp_price=float(px),
            position_size=float(kwargs["qty"]),
            position_idx=int(kwargs.get("position_idx", 2)),
            trigger_by=str(kwargs.get("trigger_by") or "LastPrice"),
        )
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/position/trading-stop",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def set_short_take_profit_limit_partial(self, **kwargs: Any) -> ExchangeCallResult:
        fn = "BybitOrderManager.set_short_take_profit_limit"
        px = kwargs.get("tp_price")
        lim_raw = kwargs.get("tp_limit_price")
        lim = lim_raw if lim_raw not in (None, "") else px
        body = {
            "category": "linear",
            "symbol": kwargs["symbol"].upper(),
            "positionIdx": kwargs.get("position_idx", 2),
            "tpslMode": "Partial",
            "takeProfit": str(px),
            "tpSize": str(kwargs.get("qty")),
            "tpTriggerBy": kwargs.get("trigger_by") or "LastPrice",
            "tpOrderType": "Limit",
            "tpLimitPrice": str(lim).strip(),
        }
        if self.dry_run:
            return dry_run_result(endpoint="/v5/position/trading-stop", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        raw = self.om.set_short_take_profit_limit(
            symbol=kwargs["symbol"],
            tp_price=float(px),
            tp_limit_price=float(str(lim).strip()),
            position_size=float(kwargs["qty"]),
            position_idx=int(kwargs.get("position_idx", 2)),
            trigger_by=str(kwargs.get("trigger_by") or "LastPrice"),
        )
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/position/trading-stop",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def short_limit_gtc(self, **kwargs: Any) -> ExchangeCallResult:
        body = short_limit_gtc(**kwargs)
        fn = "BybitOrderManager.place_limit_order (Short Limit GTC)"
        if self.dry_run:
            return dry_run_result(endpoint="/v5/order/create", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        payload = OrderPayload(
            category=body["category"],
            symbol=body["symbol"],
            side="Sell",
            order_type="Limit",
            qty=float(body["qty"]),
            price=float(body["price"]),
            position_idx=int(body["positionIdx"]),
            order_link_id=body.get("orderLinkId"),
            time_in_force="GTC",
        )
        raw = self.om.place_limit_order(payload)
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/order/create",
            canonical_function=fn,
            request_body=body,
            request_json=payload.to_json(),
            t0=t0,
            om=self.om,
        )

    def short_market_open(self, **kwargs: Any) -> ExchangeCallResult:
        fn = "BybitOrderManager.place_market_order (Short)"
        body = {
            "category": "linear",
            "symbol": kwargs["symbol"].upper(),
            "side": "Sell",
            "orderType": "Market",
            "qty": str(kwargs["qty"]),
            "positionIdx": int(kwargs.get("position_idx", 2)),
            "timeInForce": "IOC",
        }
        if kwargs.get("order_link_id"):
            body["orderLinkId"] = kwargs["order_link_id"]
        if self.dry_run:
            return dry_run_result(endpoint="/v5/order/create", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        raw = self.om.place_market_order(
            symbol=kwargs["symbol"],
            side="Sell",
            qty=float(kwargs["qty"]),
            price=None,
            position_idx=int(kwargs.get("position_idx", 2)),
            order_link_id=kwargs.get("order_link_id"),
        )
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/order/create",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def long_stop_market_conditional(self, **kwargs: Any) -> ExchangeCallResult:
        body = long_stop_market_conditional(**kwargs)
        fn = "BybitOrderManager._post /v5/order/create (long conditional stop market)"
        if self.dry_run:
            return dry_run_result(endpoint="/v5/order/create", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        raw = self.om._post("/v5/order/create", json.dumps(body))
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/order/create",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def set_long_take_profit_partial(self, **kwargs: Any) -> ExchangeCallResult:
        fn = "BybitOrderManager.set_long_take_profit"
        body = {
            "category": "linear",
            "symbol": kwargs["symbol"].upper(),
            "positionIdx": kwargs.get("position_idx", 1),
            "tpslMode": "Partial",
            "takeProfit": str(kwargs.get("tp_price")),
            "tpSize": str(kwargs.get("qty")),
            "tpTriggerBy": kwargs.get("trigger_by") or "MarkPrice",
            "tpOrderType": "Market",
        }
        if self.dry_run:
            return dry_run_result(endpoint="/v5/position/trading-stop", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        raw = self.om.set_long_take_profit(
            symbol=kwargs["symbol"],
            tp_price=float(kwargs["tp_price"]),
            position_size=float(kwargs["qty"]),
            position_idx=int(kwargs.get("position_idx", 1)),
            trigger_by=str(kwargs.get("trigger_by") or "MarkPrice"),
        )
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/position/trading-stop",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def set_long_take_profit_limit_partial(self, **kwargs: Any) -> ExchangeCallResult:
        fn = "BybitOrderManager.set_long_take_profit_limit"
        px = kwargs.get("tp_price")
        lim_raw = kwargs.get("tp_limit_price")
        lim = lim_raw if lim_raw not in (None, "") else px
        body = {
            "category": "linear",
            "symbol": kwargs["symbol"].upper(),
            "positionIdx": kwargs.get("position_idx", 1),
            "tpslMode": "Partial",
            "takeProfit": str(px),
            "tpSize": str(kwargs.get("qty")),
            "tpTriggerBy": kwargs.get("trigger_by") or "MarkPrice",
            "tpOrderType": "Limit",
            "tpLimitPrice": str(lim).strip(),
        }
        if self.dry_run:
            return dry_run_result(endpoint="/v5/position/trading-stop", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        raw = self.om.set_long_take_profit_limit(
            symbol=kwargs["symbol"],
            tp_price=float(px),
            tp_limit_price=float(str(lim).strip()),
            position_size=float(kwargs["qty"]),
            position_idx=int(kwargs.get("position_idx", 1)),
            trigger_by=str(kwargs.get("trigger_by") or "MarkPrice"),
        )
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/position/trading-stop",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )

    def set_long_stop_loss_partial(self, **kwargs: Any) -> ExchangeCallResult:
        fn = "BybitOrderManager.set_long_stop_loss"
        body = {
            "category": "linear",
            "symbol": kwargs["symbol"].upper(),
            "positionIdx": kwargs.get("position_idx", 1),
            "tpslMode": "Partial",
            "stopLoss": str(kwargs.get("sl_price")),
            "slSize": str(kwargs.get("qty")),
            "slTriggerBy": kwargs.get("trigger_by") or "MarkPrice",
        }
        if self.dry_run:
            return dry_run_result(endpoint="/v5/position/trading-stop", canonical_function=fn, request_body=body)
        t0 = time.perf_counter()
        raw = self.om.set_long_stop_loss(
            symbol=kwargs["symbol"],
            sl_price=float(kwargs["sl_price"]),
            position_size=float(kwargs["qty"]),
            position_idx=int(kwargs.get("position_idx", 1)),
            trigger_by=str(kwargs.get("trigger_by") or "MarkPrice"),
        )
        return from_bybit_post(
            raw=raw,
            endpoint="/v5/position/trading-stop",
            canonical_function=fn,
            request_body=body,
            request_json=json.dumps(body, separators=(",", ":")),
            t0=t0,
            om=self.om,
        )