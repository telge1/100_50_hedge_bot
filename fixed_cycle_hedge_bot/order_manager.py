from __future__ import annotations

from hlm.core.timebase import parse_exchange_ms, exchange_ms_to_seconds

import hashlib
import hmac
import json
import logging
import time
import uuid
from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN
from typing import Any, Mapping
from urllib.parse import urlencode

import requests

from fixed_cycle_hedge_bot.exchange_errors import ExchangeUnavailableError, is_retryable_exchange_error

logger = logging.getLogger("fixed_cycle_hedge_bot.order_manager")
logger.setLevel(logging.INFO)


@dataclass
class OrderPayload:
    category: str
    symbol: str
    side: str
    order_type: str
    price: float | None = None
    qty: float | None = None
    reduce_only: bool = False
    position_idx: int | None = None
    order_link_id: str | None = None
    trigger_price: float | None = None
    trigger_direction: int | None = None
    trigger_by: str | None = None
    close_on_trigger: bool | None = None
    order_filter: str | None = None
    slippage_tolerance_type: str | None = None
    slippage_tolerance: float | None = None
    time_in_force: str | None = None

    def to_json(self) -> str:
        body = {
            "category": self.category,
            "symbol": self.symbol,
            "side": self.side,
            "orderType": self.order_type,
            "qty": f"{self.qty}",
        }
        if self.price is not None:
            body["price"] = f"{self.price}"
        if self.reduce_only:
            body["reduceOnly"] = True
        if self.position_idx is not None:
            body["positionIdx"] = self.position_idx
        if self.order_link_id:
            body["orderLinkId"] = self.order_link_id
        if self.trigger_price is not None:
            body["triggerPrice"] = f"{self.trigger_price}"
        if self.trigger_direction is not None:
            body["triggerDirection"] = self.trigger_direction
        if self.trigger_by:
            body["triggerBy"] = self.trigger_by
        if self.close_on_trigger is not None:
            body["closeOnTrigger"] = self.close_on_trigger
        if self.order_filter:
            body["orderFilter"] = self.order_filter
        ot = str(self.order_type or "").strip()
        if ot.lower() == "limit":
            body["timeInForce"] = self.time_in_force or "GTC"
        if ot.lower() == "market":
            if self.slippage_tolerance_type:
                body["slippageToleranceType"] = self.slippage_tolerance_type
            if self.slippage_tolerance is not None:
                body["slippageTolerance"] = f"{self.slippage_tolerance}"
        if self.order_link_id and len(str(self.order_link_id)) > 36:
            raise ValueError("orderLinkId exceeds Bybit 36 character limit")
        return json.dumps(body)


class BybitOrderManager:
    def __init__(self, api_key: str, secret_key: str, base_url: str = "https://api.bybit.com") -> None:
        self.api_key = api_key
        self.secret_key = secret_key
        self.base_url = base_url.rstrip("/")
        self.recv_window = "20000"
        self._session = requests.Session()
        self._instrument_cache: dict[tuple[str, str], Mapping[str, Any]] = {}
        self._max_leverage_cache: set[tuple[str, str]] = set()
        self.last_post_error: dict[str, Any] | None = None
        self.last_get_outcome: dict[str, Any] | None = None

    def _sign(self, body: str) -> str:
        timestamp = str(int(time.time() * 1_000))
        payload = timestamp + self.api_key + self.recv_window + body
        signature = hmac.new(
            self.secret_key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        return signature, timestamp

    def _post(self, path: str, body: str, timeout: int = 10) -> Mapping[str, Any] | None:
        signature, timestamp = self._sign(body)
        headers = {
            "Content-Type": "application/json",
            "X-BAPI-API-KEY": self.api_key,
            "X-BAPI-SIGN": signature,
            "X-BAPI-SIGN-TYPE": "2",
            "X-BAPI-TIMESTAMP": timestamp,
            "X-BAPI-RECV-WINDOW": self.recv_window,
        }
        url = f"{self.base_url}{path}"
        try:
            resp = self._session.post(url, headers=headers, data=body, timeout=timeout)
            if resp.status_code != 200:
                logger.warning("Bybit POST %s failed %s – %s", path, resp.status_code, resp.text[:200])
                self.last_post_error = {"http_status": resp.status_code, "error": resp.text[:200]}
                return None
            data = resp.json()
            if data.get("retCode") != 0:
                logger.warning(
                    "Bybit POST %s returned %s %s", path, data.get("retCode"), data.get("retMsg")
                )
                self.last_post_error = data
                return None
            self.last_post_error = None
            return data
        except Exception as exc:
            self.last_post_error = {"exception": str(exc)}
            logger.exception("Bybit POST %s exception", path, exc_info=exc)
            return None

    def _get_with_outcome(
        self,
        path: str,
        params: Mapping[str, Any],
        timeout: int = 10,
        *,
        raise_on_retryable: bool = False,
    ) -> tuple[Mapping[str, Any] | None, dict[str, Any]]:
        query = urlencode({key: value for key, value in params.items() if value is not None})
        signature, timestamp = self._sign(query)
        headers = {
            "X-BAPI-API-KEY": self.api_key,
            "X-BAPI-SIGN": signature,
            "X-BAPI-SIGN-TYPE": "2",
            "X-BAPI-TIMESTAMP": timestamp,
            "X-BAPI-RECV-WINDOW": self.recv_window,
        }
        url = f"{self.base_url}{path}"
        try:
            resp = self._session.get(url, headers=headers, params=params, timeout=timeout)
            if resp.status_code != 200:
                logger.warning("Bybit GET %s failed %s – %s", path, resp.status_code, resp.text[:200])
                outcome = {
                    "path": path,
                    "http_status": resp.status_code,
                    "ret_code": None,
                    "ok": False,
                    "error_kind": "http_error",
                    "message": resp.text[:200],
                }
                return None, outcome
            try:
                data = resp.json()
            except (ValueError, json.JSONDecodeError) as exc:
                outcome = {
                    "path": path,
                    "http_status": resp.status_code,
                    "ret_code": None,
                    "ok": False,
                    "error_kind": "json_error",
                    "message": str(exc)[:200],
                }
                return None, outcome
            if not isinstance(data, Mapping):
                outcome = {
                    "path": path,
                    "http_status": resp.status_code,
                    "ret_code": None,
                    "ok": False,
                    "error_kind": "json_error",
                    "message": "response_not_object",
                }
                return None, outcome
            if data.get("retCode") != 0:
                logger.warning(
                    "Bybit GET %s returned %s %s", path, data.get("retCode"), data.get("retMsg")
                )
                outcome = {
                    "path": path,
                    "http_status": resp.status_code,
                    "ret_code": data.get("retCode"),
                    "ok": False,
                    "error_kind": "retcode_error",
                    "message": str(data.get("retMsg") or ""),
                }
                return None, outcome
            outcome = {
                "path": path,
                "http_status": resp.status_code,
                "ret_code": data.get("retCode"),
                "ok": True,
                "error_kind": None,
                "message": None,
            }
            return data, outcome
        except requests.exceptions.Timeout as exc:
            outcome = {
                "path": path,
                "http_status": None,
                "ret_code": None,
                "ok": False,
                "error_kind": "timeout",
                "message": str(exc)[:200],
            }
            if raise_on_retryable and is_retryable_exchange_error(exc):
                raise ExchangeUnavailableError(endpoint=path, original_exception=exc) from exc
            logger.exception("Bybit GET %s timeout", path, exc_info=exc)
            return None, outcome
        except requests.exceptions.ConnectionError as exc:
            outcome = {
                "path": path,
                "http_status": None,
                "ret_code": None,
                "ok": False,
                "error_kind": "connection_error",
                "message": str(exc)[:200],
            }
            if raise_on_retryable and is_retryable_exchange_error(exc):
                raise ExchangeUnavailableError(endpoint=path, original_exception=exc) from exc
            logger.exception("Bybit GET %s connection error", path, exc_info=exc)
            return None, outcome
        except Exception as exc:
            outcome = {
                "path": path,
                "http_status": None,
                "ret_code": None,
                "ok": False,
                "error_kind": "connection_error",
                "message": str(exc)[:200],
            }
            if raise_on_retryable and is_retryable_exchange_error(exc):
                raise ExchangeUnavailableError(endpoint=path, original_exception=exc) from exc
            logger.exception("Bybit GET %s exception", path, exc_info=exc)
            return None, outcome

    def _get(
        self,
        path: str,
        params: Mapping[str, Any],
        timeout: int = 10,
        *,
        raise_on_retryable: bool = False,
    ) -> Mapping[str, Any] | None:
        data, outcome = self._get_with_outcome(
            path, params, timeout=timeout, raise_on_retryable=raise_on_retryable
        )
        self.last_get_outcome = outcome
        return data

    def ensure_hedge_mode(self, symbol: str, category: str = "linear") -> bool:
        logger.info(
            "Ensuring hedge mode",
            extra={"symbol": symbol.upper(), "category": category, "mode": 3},
        )
        body = json.dumps({"symbol": symbol.upper(), "category": category, "mode": 3})
        result = self._post("/v5/position/switch-mode", body)
        logger.info(
            "Hedge mode request finished",
            extra={"symbol": symbol.upper(), "category": category, "success": bool(result)},
        )
        return bool(result)

    def set_leverage(
        self,
        symbol: str,
        buy_leverage: int | float | str,
        sell_leverage: int | float | str,
        category: str = "linear",
    ) -> bool:
        logger.info(
            "Submitting leverage update",
            extra={
                "symbol": symbol.upper(),
                "category": category,
                "buy_leverage": str(buy_leverage),
                "sell_leverage": str(sell_leverage),
            },
        )
        body = json.dumps(
            {
                "symbol": symbol.upper(),
                "category": category,
                "buyLeverage": str(buy_leverage),
                "sellLeverage": str(sell_leverage),
            }
        )
        result = self._post("/v5/position/set-leverage", body)
        logger.info(
            "Leverage update finished",
            extra={
                "symbol": symbol.upper(),
                "category": category,
                "buy_leverage": str(buy_leverage),
                "sell_leverage": str(sell_leverage),
                "success": bool(result),
            },
        )
        return bool(result)

    def _fetch_max_leverage(self, symbol: str, category: str = "linear") -> str | None:
        logger.info(
            "Fetching max leverage from instrument info",
            extra={"symbol": symbol.upper(), "category": category},
        )
        instrument = self.fetch_instrument_info(symbol, category)
        if not instrument:
            logger.warning(
                "Max leverage fetch failed: instrument info missing",
                extra={"symbol": symbol.upper(), "category": category},
            )
            return None
        leverage_filter = instrument.get("leverageFilter") or {}
        max_leverage = leverage_filter.get("maxLeverage")
        if not max_leverage:
            logger.warning("Bybit max leverage missing for %s", symbol.upper())
            return None
        logger.info(
            "Fetched max leverage",
            extra={"symbol": symbol.upper(), "category": category, "max_leverage": str(max_leverage)},
        )
        return str(max_leverage)

    def ensure_max_leverage(self, symbol: str, category: str = "linear") -> bool:
        cache_key = (category, symbol.upper())
        if cache_key in self._max_leverage_cache:
            logger.info(
                "Max leverage already ensured",
                extra={"symbol": symbol.upper(), "category": category},
            )
            return True
        max_leverage = self._fetch_max_leverage(symbol, category)
        if not max_leverage:
            logger.warning(
                "Unable to ensure max leverage",
                extra={"symbol": symbol.upper(), "category": category},
            )
            return False
        logger.info(
            "Setting exchange leverage to max for %s",
            symbol.upper(),
            extra={"symbol": symbol.upper(), "category": category, "max_leverage": max_leverage},
        )
        if not self.set_leverage(symbol, max_leverage, max_leverage, category):
            logger.warning(
                "Setting max leverage failed",
                extra={"symbol": symbol.upper(), "category": category, "max_leverage": max_leverage},
            )
            return False
        self._max_leverage_cache.add(cache_key)
        logger.info(
            "Max leverage ensured and cached",
            extra={"symbol": symbol.upper(), "category": category, "max_leverage": max_leverage},
        )
        return True

    def fetch_wallet_balance(self, account_type: str = "UNIFIED", coin: str = "USDT") -> tuple[float | None, str | None]:
        params = {"accountType": account_type.upper()}
        if coin:
            params["coin"] = coin.upper()
        data = self._get("/v5/account/wallet-balance", params)
        if not data:
            return None, None
        result = data.get("result") or {}
        entries = result.get("list") or []
        for entry in entries:
            for field_name, metric in (
                ("totalMarginBalance", "total_margin_balance"),
                ("totalEquity", "total_equity"),
                ("totalWalletBalance", "total_wallet_balance"),
            ):
                value = entry.get(field_name)
                if value is None:
                    continue
                try:
                    return float(value), metric
                except (TypeError, ValueError):
                    continue
            coin_value = entry.get("coin")
            if isinstance(coin_value, list):
                coin_value = coin_value[0] if coin_value else None
            if coin_value and coin and str(coin_value).upper() != coin.upper():
                continue
            for field_name in ("walletBalance", "equity", "availableBalance"):
                value = entry.get(field_name)
                if value is None:
                    continue
                try:
                    return float(value), field_name
                except (TypeError, ValueError):
                    continue
        return None, None

    def _format_transfer_amount(self, amount: Decimal) -> str:
        quantized = amount.quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
        text = format(quantized, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text or "0"

    def create_universal_transfer(
        self,
        coin: str,
        amount: str | float,
        from_member_id: str,
        to_member_id: str,
        from_account_type: str,
        to_account_type: str,
        transfer_id: str | None = None,
    ) -> dict[str, Any]:
        transfer_id = transfer_id or str(uuid.uuid4())
        coin_upper = coin.upper()
        decimal_amount = Decimal(str(amount))
        formatted_amount = self._format_transfer_amount(decimal_amount)
        payload = {
            "transferId": transfer_id,
            "coin": coin_upper,
            "amount": formatted_amount,
            "fromMemberId": from_member_id,
            "toMemberId": to_member_id,
            "fromAccountType": from_account_type.upper(),
            "toAccountType": to_account_type.upper(),
        }
        body = json.dumps(payload)
        signature, timestamp = self._sign(body)
        headers = {
            "Content-Type": "application/json",
            "X-BAPI-API-KEY": self.api_key,
            "X-BAPI-SIGN": signature,
            "X-BAPI-SIGN-TYPE": "2",
            "X-BAPI-TIMESTAMP": timestamp,
            "X-BAPI-RECV-WINDOW": self.recv_window,
        }
        url = f"{self.base_url}/v5/asset/transfer/universal-transfer"
        try:
            response = self._session.post(url, headers=headers, data=body, timeout=10)
        except Exception as exc:
            logger.exception("Universal transfer request failed", exc_info=exc)
            return {
                "ok": False,
                "error": str(exc),
                "transfer_id": transfer_id,
                "raw_response": None,
            }
        try:
            data = response.json()
        except ValueError:
            data = {"http_status": response.status_code, "text": response.text}
        raw_response = data
        if response.status_code != 200:
            return {
                "ok": False,
                "error": f"HTTP {response.status_code}",
                "transfer_id": transfer_id,
                "raw_response": raw_response,
            }
        if data.get("retCode") != 0:
            return {
                "ok": False,
                "error": f"{data.get('retCode')} {data.get('retMsg')}",
                "transfer_id": transfer_id,
                "raw_response": raw_response,
            }
        result = (data.get("result") or {}).copy()
        status = result.get("status") or "STATUS_UNKNOWN"
        return {
            "ok": True,
            "transfer_id": transfer_id,
            "status": status,
            "raw_response": raw_response,
        }

    def place_limit_order(self, payload: OrderPayload) -> Mapping[str, Any] | None:
        return self._post("/v5/order/create", payload.to_json())

    def place_market_order(
        self,
        *,
        symbol: str,
        side: str,
        qty: float,
        price: float | None,
        position_idx: int,
        category: str = "linear",
        order_link_id: str | None = None,
    ) -> Mapping[str, Any] | None:
        normalized_qty = self.normalize_qty(symbol, qty, category)
        if normalized_qty <= 0:
            logger.warning("Bybit market order skipped due to zero qty for %s", symbol.upper())
            return None
        body = {
            "category": category,
            "symbol": symbol.upper(),
            "side": side,
            "orderType": "Market",
            "qty": f"{normalized_qty}",
            "positionIdx": position_idx,
            "timeInForce": "IOC",
        }
        if order_link_id:
            body["orderLinkId"] = order_link_id
        return self._post("/v5/order/create", json.dumps(body))

    def place_reduce_market_order(
        self,
        *,
        symbol: str,
        side: str,
        qty: float,
        position_idx: int,
        category: str = "linear",
        order_link_id: str | None = None,
        trigger_price: float | None = None,
        trigger_direction: int | None = None,
        trigger_by: str | None = None,
        close_on_trigger: bool = False,
    ) -> Mapping[str, Any] | None:
        normalized_qty = self.normalize_qty(symbol, qty, category)
        if normalized_qty <= 0:
            logger.warning("Bybit reduce market order skipped due to zero qty for %s", symbol.upper())
            return None
        body = {
            "category": category,
            "symbol": symbol.upper(),
            "side": side,
            "orderType": "Market",
            "qty": f"{normalized_qty}",
            "positionIdx": position_idx,
            "reduceOnly": True,
            "timeInForce": "IOC",
        }
        if order_link_id:
            body["orderLinkId"] = order_link_id
        if trigger_price is not None:
            body["triggerPrice"] = f"{trigger_price}"
        if trigger_direction is not None:
            body["triggerDirection"] = trigger_direction
        if trigger_by:
            body["triggerBy"] = trigger_by
        if close_on_trigger:
            body["closeOnTrigger"] = True
        return self._post("/v5/order/create", json.dumps(body))

    def cancel_order(
        self,
        order_id: str,
        *,
        symbol: str | None = None,
        category: str = "linear",
    ) -> bool:
        payload: dict[str, Any] = {"orderId": order_id, "category": category}
        if symbol:
            payload["symbol"] = symbol.upper()
        result = self._post("/v5/order/cancel", json.dumps(payload))
        return bool(result)

    def cancel_all_orders(self, *, symbol: str, category: str = "linear") -> bool:
        """P7A: delegate to selective cancel when HLM LIVE guards the symbol."""
        try:
            from fixed_cycle_hedge_bot.order_cancel_scope_v1 import cancel_symbol_orders_for_bot_safety

            out = cancel_symbol_orders_for_bot_safety(self, symbol=symbol, category=category)
            if isinstance(out, dict):
                return bool(out.get("ok"))
            return bool(out)
        except Exception as exc:
            logger.warning("cancel_all_orders_scope_fallback symbol=%s err=%s", symbol, exc)
        payload = {"category": category, "symbol": symbol.upper()}
        result = self._post("/v5/order/cancel-all", json.dumps(payload))
        return bool(result)

    def set_take_profit(self, symbol: str, tp_price: float, position_idx: int = 1) -> Mapping[str, Any] | None:
        return self.set_position_trading_stop(symbol=symbol, position_idx=position_idx, take_profit=tp_price)

    def _set_partial_position_exit(
        self,
        *,
        symbol: str,
        position_idx: int,
        category: str,
        trigger_field: str,
        trigger_price: float,
        size_field: str,
        position_size: float,
        trigger_by_field: str,
        trigger_by: str,
        order_type_field: str,
        side: str,
        order_type: str = "Market",
        limit_price_field: str | None = None,
        limit_price: float | None = None,
    ) -> Mapping[str, Any] | None:
        normalized_qty = self.normalize_qty(symbol, position_size, category)
        if normalized_qty <= 0 or trigger_price <= 0:
            return None
        payload = {
            "category": category,
            "symbol": symbol.upper(),
            "positionIdx": position_idx,
            trigger_field: f"{trigger_price}",
            size_field: f"{normalized_qty}",
            trigger_by_field: trigger_by,
            "tpslMode": "Partial",
            order_type_field: order_type,
            "reduceOnly": True,
            "closeOnTrigger": True,
            "side": side,
        }
        if order_type == "Limit" and limit_price_field and limit_price is not None:
            payload[limit_price_field] = f"{limit_price}"
        return self._post("/v5/position/trading-stop", json.dumps(payload))

    def _clear_partial_position_exit(
        self,
        *,
        symbol: str,
        position_idx: int,
        category: str,
        field_name: str,
    ) -> Mapping[str, Any] | None:
        payload = {"category": category, "symbol": symbol.upper(), "positionIdx": position_idx, field_name: ""}
        return self._post("/v5/position/trading-stop", json.dumps(payload))

    def set_long_take_profit(
        self,
        *,
        symbol: str,
        tp_price: float,
        position_size: float,
        position_idx: int = 1,
        category: str = "linear",
        trigger_by: str = "MarkPrice",
    ) -> Mapping[str, Any] | None:
        return self._set_partial_position_exit(
            symbol=symbol,
            position_idx=position_idx,
            category=category,
            trigger_field="takeProfit",
            trigger_price=tp_price,
            size_field="tpSize",
            position_size=position_size,
            trigger_by_field="tpTriggerBy",
            trigger_by=trigger_by,
            order_type_field="tpOrderType",
            side="Sell",
        )

    def set_long_stop_loss(
        self,
        *,
        symbol: str,
        sl_price: float,
        position_size: float,
        position_idx: int = 1,
        category: str = "linear",
        trigger_by: str = "MarkPrice",
    ) -> Mapping[str, Any] | None:
        return self._set_partial_position_exit(
            symbol=symbol,
            position_idx=position_idx,
            category=category,
            trigger_field="stopLoss",
            trigger_price=sl_price,
            size_field="slSize",
            position_size=position_size,
            trigger_by_field="slTriggerBy",
            trigger_by=trigger_by,
            order_type_field="slOrderType",
            side="Sell",
        )

    def set_short_take_profit(
        self,
        *,
        symbol: str,
        tp_price: float,
        position_size: float,
        position_idx: int = 2,
        category: str = "linear",
        trigger_by: str = "LastPrice",
    ) -> Mapping[str, Any] | None:
        return self._set_partial_position_exit(
            symbol=symbol,
            position_idx=position_idx,
            category=category,
            trigger_field="takeProfit",
            trigger_price=tp_price,
            size_field="tpSize",
            position_size=position_size,
            trigger_by_field="tpTriggerBy",
            trigger_by=trigger_by,
            order_type_field="tpOrderType",
            side="Buy",
            order_type="Market",
        )

    def set_long_take_profit_limit(
        self,
        *,
        symbol: str,
        tp_price: float,
        tp_limit_price: float,
        position_size: float,
        position_idx: int = 1,
        category: str = "linear",
        trigger_by: str = "MarkPrice",
    ) -> Mapping[str, Any] | None:
        return self._set_partial_position_exit(
            symbol=symbol,
            position_idx=position_idx,
            category=category,
            trigger_field="takeProfit",
            trigger_price=tp_price,
            size_field="tpSize",
            position_size=position_size,
            trigger_by_field="tpTriggerBy",
            trigger_by=trigger_by,
            order_type_field="tpOrderType",
            side="Sell",
            order_type="Limit",
            limit_price_field="tpLimitPrice",
            limit_price=tp_limit_price,
        )

    def set_short_take_profit_limit(
        self,
        *,
        symbol: str,
        tp_price: float,
        tp_limit_price: float,
        position_size: float,
        position_idx: int = 2,
        category: str = "linear",
        trigger_by: str = "LastPrice",
    ) -> Mapping[str, Any] | None:
        return self._set_partial_position_exit(
            symbol=symbol,
            position_idx=position_idx,
            category=category,
            trigger_field="takeProfit",
            trigger_price=tp_price,
            size_field="tpSize",
            position_size=position_size,
            trigger_by_field="tpTriggerBy",
            trigger_by=trigger_by,
            order_type_field="tpOrderType",
            side="Buy",
            order_type="Limit",
            limit_price_field="tpLimitPrice",
            limit_price=tp_limit_price,
        )

    def set_short_stop_loss(
        self,
        *,
        symbol: str,
        sl_price: float,
        position_size: float,
        position_idx: int = 2,
        category: str = "linear",
        trigger_by: str = "MarkPrice",
    ) -> Mapping[str, Any] | None:
        return self._set_partial_position_exit(
            symbol=symbol,
            position_idx=position_idx,
            category=category,
            trigger_field="stopLoss",
            trigger_price=sl_price,
            size_field="slSize",
            position_size=position_size,
            trigger_by_field="slTriggerBy",
            trigger_by=trigger_by,
            order_type_field="slOrderType",
            side="Buy",
        )

    def clear_long_take_profit(
        self,
        *,
        symbol: str,
        position_idx: int = 1,
        category: str = "linear",
    ) -> Mapping[str, Any] | None:
        return self._clear_partial_position_exit(
            symbol=symbol,
            position_idx=position_idx,
            category=category,
            field_name="takeProfit",
        )

    def clear_short_stop_loss(
        self,
        *,
        symbol: str,
        position_idx: int = 2,
        category: str = "linear",
    ) -> Mapping[str, Any] | None:
        return self._clear_partial_position_exit(
            symbol=symbol,
            position_idx=position_idx,
            category=category,
            field_name="stopLoss",
        )

    def clear_short_take_profit(
        self,
        *,
        symbol: str,
        position_idx: int = 2,
        category: str = "linear",
    ) -> Mapping[str, Any] | None:
        """Clear partial short take-profit (hedge_close_25 trading-stop) without touching SL."""
        return self._clear_partial_position_exit(
            symbol=symbol,
            position_idx=position_idx,
            category=category,
            field_name="takeProfit",
        )

    def set_position_trading_stop(
        self,
        *,
        symbol: str,
        position_idx: int,
        category: str = "linear",
        take_profit: float | None = None,
        stop_loss: float | None = None,
    ) -> Mapping[str, Any] | None:
        payload = {"symbol": symbol.upper(), "positionIdx": position_idx, "category": category}
        if take_profit is not None:
            payload["tpPrice"] = f"{take_profit}"
            payload["tpTriggerBy"] = "MarkPrice"
        if stop_loss is not None:
            payload["slPrice"] = f"{stop_loss}"
            payload["slTriggerBy"] = "MarkPrice"
        payload["triggerBy"] = "MarkPrice"
        return self._post("/v5/position/trading-stop", json.dumps(payload))

    def set_full_position_trading_stop(
        self,
        *,
        symbol: str,
        position_idx: int,
        category: str = "linear",
        take_profit: float | None = None,
        stop_loss: float | None = None,
        trigger_by: str = "LastPrice",
    ) -> Mapping[str, Any] | None:
        """
        Configure a full-position TP/SL via Bybit /v5/position/trading-stop.

        This uses the documented V5 field names:
        - takeProfit / stopLoss
        - tpTriggerBy / slTriggerBy
        - tpOrderType / slOrderType
        - tpslMode = "Full"
        """
        payload: dict[str, Any] = {
            "category": category,
            "symbol": symbol.upper(),
            "positionIdx": position_idx,
            "tpslMode": "Full",
        }
        try:
            tp_val = Decimal(str(take_profit)) if take_profit is not None and take_profit != "" else None
        except Exception:
            tp_val = None
        try:
            sl_val = Decimal(str(stop_loss)) if stop_loss is not None and stop_loss != "" else None
        except Exception:
            sl_val = None
        if tp_val is not None and tp_val > 0:
            payload["takeProfit"] = format(tp_val, "f")
            payload["tpTriggerBy"] = trigger_by
            payload["tpOrderType"] = "Market"
        if sl_val is not None and sl_val > 0:
            payload["stopLoss"] = format(sl_val, "f")
            payload["slTriggerBy"] = trigger_by
            payload["slOrderType"] = "Market"
        return self._post("/v5/position/trading-stop", json.dumps(payload))

    def fetch_open_orders(
        self,
        symbol: str | None = None,
        category: str = "linear",
        settle_coin: str | None = None,
    ) -> list[Mapping[str, Any]] | None:
        params: dict[str, Any] = {"category": category}
        if symbol:
            params["symbol"] = symbol.upper()
        elif settle_coin:
            params["settleCoin"] = settle_coin.upper()
        data = self._get("/v5/order/realtime", params, raise_on_retryable=True)
        if not data:
            return None
        result = data.get("result") or {}
        return result.get("list", []) or result.get("data", []) or []

    def fetch_execution_list(
        self,
        symbol: str | None = None,
        category: str = "linear",
        *,
        order_id: str | None = None,
        order_link_id: str | None = None,
        limit: int = 100,
        start_time_ms: int | None = None,
        cursor: str | None = None,
    ) -> list[Mapping[str, Any]] | None:
        page = self.fetch_execution_list_result(
            symbol=symbol,
            category=category,
            order_id=order_id,
            order_link_id=order_link_id,
            limit=limit,
            start_time_ms=start_time_ms,
            cursor=cursor,
        )
        if not page or not page.get("ok"):
            return None
        return list(page.get("list") or [])

    def fetch_execution_list_result(
        self,
        symbol: str | None = None,
        category: str = "linear",
        *,
        order_id: str | None = None,
        order_link_id: str | None = None,
        limit: int = 100,
        start_time_ms: int | None = None,
        cursor: str | None = None,
    ) -> dict[str, Any] | None:
        params: dict[str, Any] = {"category": category, "limit": max(1, min(int(limit), 100))}
        if symbol:
            params["symbol"] = symbol.upper()
        if order_id:
            params["orderId"] = order_id
        if order_link_id:
            params["orderLinkId"] = order_link_id
        if start_time_ms is not None:
            params["startTime"] = int(start_time_ms)
        if cursor:
            params["cursor"] = cursor
        data = self._get("/v5/execution/list", params, raise_on_retryable=True)
        if not data:
            return None
        result = data.get("result") or {}
        rows = result.get("list", []) or result.get("data", []) or []
        return {
            "ok": True,
            "list": list(rows),
            "nextPageCursor": result.get("nextPageCursor") or result.get("cursor"),
        }

    def fetch_order_history(
        self,
        symbol: str | None = None,
        category: str = "linear",
        *,
        order_id: str | None = None,
        order_link_id: str | None = None,
        limit: int = 20,
    ) -> list[Mapping[str, Any]] | None:
        params: dict[str, Any] = {"category": category, "limit": limit}
        if symbol:
            params["symbol"] = symbol.upper()
        if order_id:
            params["orderId"] = order_id
        if order_link_id:
            params["orderLinkId"] = order_link_id
        data = self._get("/v5/order/history", params, raise_on_retryable=True)
        if not data:
            return None
        result = data.get("result") or {}
        return result.get("list", []) or result.get("data", []) or []

    def fetch_closed_pnl(
        self,
        symbol: str | None = None,
        category: str = "linear",
        *,
        limit: int = 100,
        start_time_ms: int | None = None,
        end_time_ms: int | None = None,
        cursor: str | None = None,
    ) -> list[Mapping[str, Any]] | None:
        params: dict[str, Any] = {"category": category, "limit": max(1, min(limit, 100))}
        if symbol:
            params["symbol"] = symbol.upper()
        if start_time_ms is not None:
            params["startTime"] = int(start_time_ms)
        if end_time_ms is not None:
            params["endTime"] = int(end_time_ms)
        if cursor:
            params["cursor"] = cursor
        data = self._get("/v5/position/closed-pnl", params)
        if not data:
            return None
        result = data.get("result") or {}
        return result.get("list", []) or result.get("data", []) or []

    def fetch_positions(
        self,
        symbol: str | None = None,
        category: str = "linear",
        settle_coin: str | None = None,
    ) -> list[Mapping[str, Any]]:
        """Legacy list return — transport failures surface as ``[]`` (unchanged for Fixed Cycle)."""
        read = self.fetch_positions_read_result(
            symbol=symbol, category=category, settle_coin=settle_coin
        )
        if not read.get("ok"):
            return []
        positions = read.get("positions")
        return list(positions) if isinstance(positions, list) else []

    def fetch_positions_read_result(
        self,
        symbol: str | None = None,
        category: str = "linear",
        settle_coin: str | None = None,
    ) -> dict[str, Any]:
        """
        Strict HLM positions read — does not treat transport failure as an empty book.

        ``positions`` is ``None`` when transport/read failed; ``[]`` when success with no rows.
        """
        params: dict[str, Any] = {"category": category}
        sym = symbol.upper() if symbol else None
        if sym:
            params["symbol"] = sym
        elif settle_coin:
            params["settleCoin"] = settle_coin.upper()
        path = "/v5/position/list"
        data, outcome = self._get_with_outcome(path, params)
        recv = time.time()
        exchange_ms = parse_exchange_ms(
            data.get("time") if isinstance(data, Mapping) else None
        )
        observation_ts = exchange_ms_to_seconds(exchange_ms)
        self.last_get_outcome = outcome
        if outcome.get("path") and outcome.get("path") != path:
            return {
                "ok": False,
                "transport_status": "outcome_path_mismatch",
                "data_validity": "unknown",
                "positions": None,
                "reason": "last_get_outcome_path_mismatch",
                "http_status": outcome.get("http_status"),
                "ret_code": outcome.get("ret_code"),
                "message": outcome.get("message"),
                "received_timestamp": recv,
                "observation_timestamp": None,
            }
        if not data:
            kind = str(outcome.get("error_kind") or "read_failed")
            return {
                "ok": False,
                "transport_status": kind,
                "data_validity": "unknown",
                "positions": None,
                "reason": kind,
                "http_status": outcome.get("http_status"),
                "ret_code": outcome.get("ret_code"),
                "message": outcome.get("message"),
                "received_timestamp": recv,
                "observation_timestamp": None,
            }
        result = data.get("result") if isinstance(data, Mapping) else {}
        if not isinstance(result, Mapping):
            return {
                "ok": False,
                "transport_status": "success",
                "data_validity": "invalid_shape",
                "positions": None,
                "reason": "result_missing",
                "http_status": outcome.get("http_status"),
                "ret_code": outcome.get("ret_code"),
                "message": "result_not_object",
                "received_timestamp": recv,
                "observation_timestamp": None,
            }
        if "list" not in result:
            return {
                "ok": False,
                "transport_status": "success",
                "data_validity": "invalid_shape",
                "positions": None,
                "reason": "list_missing",
                "http_status": outcome.get("http_status"),
                "ret_code": outcome.get("ret_code"),
                "message": None,
                "received_timestamp": recv,
                "observation_timestamp": None,
            }
        raw_list = result.get("list")
        if raw_list is None:
            return {
                "ok": False,
                "transport_status": "success",
                "data_validity": "invalid_shape",
                "positions": None,
                "reason": "list_null",
                "http_status": outcome.get("http_status"),
                "ret_code": outcome.get("ret_code"),
                "message": None,
                "received_timestamp": recv,
                "observation_timestamp": None,
            }
        if isinstance(raw_list, (str, dict, Mapping)) or not isinstance(raw_list, list):
            return {
                "ok": False,
                "transport_status": "success",
                "data_validity": "invalid_shape",
                "positions": None,
                "reason": "list_not_array",
                "http_status": outcome.get("http_status"),
                "ret_code": outcome.get("ret_code"),
                "message": None,
                "received_timestamp": recv,
                "observation_timestamp": None,
            }
        validity = "valid"
        reason: str | None = None
        cleaned: list[Mapping[str, Any]] = []
        for row in raw_list:
            if not isinstance(row, Mapping):
                validity = "invalid_fields"
                reason = "position_row_not_object"
                break
            idx_raw = row.get("positionIdx")
            sym_raw = row.get("symbol")
            if sym and sym_raw and str(sym_raw).upper() != sym:
                continue
            try:
                int(idx_raw)
            except (TypeError, ValueError):
                validity = "invalid_fields"
                reason = "position_idx_invalid"
                break
            size_raw = row.get("size")
            if size_raw is None:
                validity = "invalid_fields"
                reason = "size_missing"
                break
            try:
                sz = Decimal(str(size_raw))
            except Exception:
                validity = "invalid_fields"
                reason = "size_not_numeric"
                break
            if not sz.is_finite() or sz < 0:
                validity = "invalid_fields"
                reason = "size_invalid"
                break
            cleaned.append(row)
        if validity != "valid":
            return {
                "ok": False,
                "transport_status": "success",
                "data_validity": validity,
                "positions": None,
                "reason": reason,
                "http_status": outcome.get("http_status"),
                "ret_code": outcome.get("ret_code"),
                "message": None,
                "received_timestamp": recv,
                "observation_timestamp": None,
            }
        return {
            "ok": True,
            "transport_status": "success",
            "data_validity": "valid",
            "positions": cleaned,
            "reason": None,
            "http_status": outcome.get("http_status"),
            "ret_code": outcome.get("ret_code"),
            "message": None,
            "received_timestamp": recv,
            "observation_timestamp": observation_ts,
            "exchange_time_ms": exchange_ms,
        }

    def fetch_instrument_info(self, symbol: str, category: str = "linear") -> Mapping[str, Any] | None:
        cache_key = (category, symbol.upper())
        cached = self._instrument_cache.get(cache_key)
        if cached:
            return cached
        data = self._get("/v5/market/instruments-info", {"category": category, "symbol": symbol.upper()})
        if not data:
            return None
        result = data.get("result") or {}
        instruments = result.get("list") or []
        if not instruments:
            logger.warning("Bybit instrument info missing for %s", symbol.upper())
            return None
        instrument = instruments[0]
        self._instrument_cache[cache_key] = instrument
        return instrument

    def get_cached_instrument_rules(
        self, symbol: str, category: str = "linear"
    ) -> dict[str, Decimal] | None:
        cache_key = (category, symbol.upper())
        instrument = self._instrument_cache.get(cache_key)
        if not instrument:
            return None
        price_filter = instrument.get("priceFilter") or {}
        lot_size_filter = instrument.get("lotSizeFilter") or {}
        tick_size = Decimal(str(price_filter.get("tickSize") or "0"))
        qty_step = Decimal(str(lot_size_filter.get("qtyStep") or "0"))
        min_order_qty = Decimal(str(lot_size_filter.get("minOrderQty") or "0"))
        min_notional = Decimal(str(lot_size_filter.get("minNotionalValue") or "0"))
        rules: dict[str, Decimal] = {
            "tick_size": tick_size,
            "qty_step": qty_step,
            "min_order_qty": min_order_qty,
            "min_notional": min_notional,
        }
        return rules

    def fetch_mark_price(self, symbol: str, category: str = "linear") -> float | None:
        data = self._get("/v5/market/tickers", {"symbol": symbol.upper(), "category": category})
        if not data:
            return None
        result = data.get("result") or {}
        tickers = result.get("list") or []
        if not tickers:
            return None
        ticker = tickers[0]
        price = ticker.get("markPrice") or ticker.get("lastPrice")
        try:
            return float(price)
        except (TypeError, ValueError):
            return None

    def fetch_last_price(self, symbol: str, category: str = "linear") -> float | None:
        data = self._get("/v5/market/tickers", {"symbol": symbol.upper(), "category": category})
        if not data:
            return None
        result = data.get("result") or {}
        tickers = result.get("list") or []
        if not tickers:
            return None
        ticker = tickers[0]
        price = ticker.get("lastPrice")
        try:
            return float(price)
        except (TypeError, ValueError):
            return None

    def fetch_best_ask(self, symbol: str, category: str = "linear") -> float | None:
        data = self._get("/v5/market/tickers", {"symbol": symbol.upper(), "category": category})
        if not data:
            return None
        result = data.get("result") or {}
        tickers = result.get("list") or []
        if not tickers:
            return None
        ticker = tickers[0]
        price = (
            ticker.get("ask1Price")
            or ticker.get("bestAskPrice")
            or ticker.get("askPrice")
            or ticker.get("bestAsk")
        )
        try:
            return float(price)
        except (TypeError, ValueError):
            return None

    def normalize_price(self, symbol: str, price: float, category: str = "linear") -> float:
        if price <= 0:
            return price
        instrument = self.fetch_instrument_info(symbol, category)
        if not instrument:
            return price
        price_filter = instrument.get("priceFilter") or {}
        tick_size = Decimal(str(price_filter.get("tickSize") or "0"))
        if tick_size <= 0:
            return price
        normalized_ticks = (Decimal(str(price)) / tick_size).to_integral_value(rounding=ROUND_DOWN)
        normalized = normalized_ticks * tick_size
        if normalized <= 0:
            normalized = tick_size
        return float(normalized)

    def normalize_qty(self, symbol: str, qty: float, category: str = "linear") -> float:
        if qty <= 0:
            return 0.0
        instrument = self.fetch_instrument_info(symbol, category)
        if not instrument:
            return qty
        lot_size_filter = instrument.get("lotSizeFilter") or {}
        qty_step = Decimal(str(lot_size_filter.get("qtyStep") or "0"))
        min_order_qty = Decimal(str(lot_size_filter.get("minOrderQty") or "0"))
        max_order_qty = Decimal(str(lot_size_filter.get("maxOrderQty") or "0"))
        requested = Decimal(str(qty))

        normalized = requested
        if qty_step > 0:
            normalized = (requested / qty_step).to_integral_value(rounding=ROUND_DOWN) * qty_step

        if normalized <= 0 and min_order_qty > 0:
            normalized = min_order_qty
        elif min_order_qty > 0 and normalized < min_order_qty:
            normalized = min_order_qty

        if max_order_qty > 0 and normalized > max_order_qty:
            normalized = max_order_qty
            if qty_step > 0:
                normalized = (normalized / qty_step).to_integral_value(rounding=ROUND_DOWN) * qty_step

        return float(normalized)
