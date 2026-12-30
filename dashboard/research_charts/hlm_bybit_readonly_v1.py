"""HLM Phase C — private Bybit REST reads (fail-closed, no writes)."""

from __future__ import annotations

from hlm.core.timebase import earliest_exchange_ms

import hashlib
import hmac
import logging
import os
import sys
import time
import urllib.parse
from decimal import Decimal
from pathlib import Path
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev

logger = logging.getLogger(__name__)


class HlmPrivateReadBlocked(RuntimeError):
    """Raised when private read gate fails."""


def assert_private_read_allowed() -> None:
    if os.environ.get("HLM_PRIVATE_READ_ENABLED", "").strip() != "1":
        raise HlmPrivateReadBlocked("private read requires HLM_PRIVATE_READ_ENABLED=1")
    hlm_dev.assert_orders_sandbox()
    with hlm_dev.manual_box_credentials_import_scope():
        from research.manual_long_box_live_sync_v1.order_settings.config import load_dotenv_chain

        load_dotenv_chain()
    if not os.environ.get("BYBIT_API_KEY", "").strip() or not os.environ.get("BYBIT_API_SECRET", "").strip():
        raise HlmPrivateReadBlocked("BYBIT credentials missing (env via pools order_settings)")


def _load_order_manager():
    assert_private_read_allowed()
    with hlm_dev.manual_box_credentials_import_scope():
        from research.manual_long_box_live_sync_v1.order_settings.config import load_settings
        from research.manual_long_box_live_sync_v1.order_settings.credentials import build_order_manager

        settings = load_settings()
        return build_order_manager(settings, require_armed=False)


def _signed_get(om, path: str, params: dict[str, str]) -> dict[str, Any]:
    """Delegate to canonical OM signer (urlencode + SIGN-TYPE 2) — not hand-rolled query strings."""
    if hasattr(om, "_get"):
        try:
            data = om._get(path, dict(params), timeout=10)
        except Exception as exc:
            return {"ok": False, "retCode": -1, "retMsg": str(exc)[:200], "result": {}}
    else:
        import requests

        try:
            base_url = getattr(om, "base_url", "https://api.bybit.com")
            recv_window = "20000"
            query_string = "&".join([f"{k}={v}" for k, v in sorted(params.items())])
            timestamp = str(int(time.time() * 1000))
            params_to_sign = timestamp + om.api_key + recv_window + query_string
            signature = hmac.new(
                om.secret_key.encode("utf-8"),
                params_to_sign.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            headers = {
                "X-BAPI-API-KEY": om.api_key,
                "X-BAPI-SIGN": signature,
                "X-BAPI-SIGN-TYPE": "2",
                "X-BAPI-TIMESTAMP": timestamp,
                "X-BAPI-RECV-WINDOW": recv_window,
            }
            session = getattr(om, "_session", None) or requests
            resp = session.get(f"{base_url}{path}", headers=headers, params=params, timeout=10)
            data = resp.json()
        except Exception as exc:
            return {"ok": False, "retCode": -1, "retMsg": str(exc)[:200], "result": {}}

    if not data or not isinstance(data, dict):
        return {"ok": False, "retCode": -1, "retMsg": "empty_response", "result": {}}
    if data.get("retCode") != 0:
        return {"ok": False, "retCode": data.get("retCode"), "retMsg": data.get("retMsg"), "result": {}}
    return {"ok": True, "result": data.get("result") or {}}


def _normalize_position_row(raw: dict[str, Any]) -> dict[str, Any]:
    size = Decimal(str(raw.get("size") or "0"))
    return {
        "symbol": str(raw.get("symbol") or "").upper(),
        "positionIdx": int(raw.get("positionIdx") or 0),
        "side": str(raw.get("side") or ""),
        "size": format(size, "f"),
        "avgPrice": str(raw.get("avgPrice") or ""),
        "markPrice": str(raw.get("markPrice") or ""),
        "liqPrice": str(raw.get("liqPrice") or ""),
        "positionStatus": str(raw.get("positionStatus") or ""),
        "isReduceOnly": bool(raw.get("isReduceOnly")),
        "leverage": str(raw.get("leverage") or ""),
        "seq": raw.get("seq"),
    }


def fetch_positions(symbol: str) -> dict[str, Any]:
    om = _load_order_manager()
    sym = symbol.strip().upper()
    cursor = None
    seen_cursors = set()
    exchange_times = []
    positions = {}

    while True:
        kwargs = {"symbol": sym, "include_metadata": True}
        if cursor:
            kwargs["cursor"] = cursor

        result = om.fetch_positions_direct(**kwargs)
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.RECONCILIATION,
                event_name='rest_position_page_observed',
                message='rest position page observed',
                decision="observed",
                inputs={"symbol": sym, "cursor_present": bool(cursor)},
                result={
                "ok": result.get("ok"),
                "exchange_time_ms": result.get("exchange_time_ms"),
                "next_cursor_present": bool(result.get("next_page_cursor")),
                "rows": [
                    {
                        key: (row.get("info") or row).get(key)
                        for key in (
                            "symbol", "positionIdx", "side", "size",
                            "avgPrice", "entryPrice", "updatedTime",
                            "takeProfit", "stopLoss",
                        )
                    }
                    for row in (result.get("rows") or [])
                    if isinstance(row, dict)
                ],
            },
            )
        except Exception:
            pass

        if not result.get("ok"):
            return {"ok": False, "reason": "positions_read_incomplete"}

        exchange_times.append(result.get("exchange_time_ms"))

        for row in result["rows"]:
            info = row.get("info") or row
            norm = _normalize_position_row(
                info if isinstance(info, dict) else row
            )
            key = (norm["symbol"], norm["positionIdx"])
            previous = positions.get(key)

            if previous is not None:
                if (
                    Decimal(previous["size"]) != Decimal(norm["size"])
                    or previous["side"] != norm["side"]
                ):
                    return {
                        "ok": False,
                        "reason": "positions_changed_during_pagination",
                    }
                continue

            positions[key] = norm

        # A complete symbol-scoped hedge position pair needs no next page.
        if cursor is None and set(positions) == {(sym, 1), (sym, 2)}:
            page_rows = [row.get("info") or row for row in result["rows"]]
            if len(page_rows) == 2 and all(
                isinstance(row, dict)
                and str(row.get("symbol") or "").upper() == sym
                and str(row.get("positionIdx")) in ("1", "2")
                for row in page_rows
            ):
                try:
                    page_sizes = [
                        Decimal(str(row["size"])) for row in page_rows
                    ]
                except (KeyError, ArithmeticError, TypeError, ValueError):
                    pass
                else:
                    if all(
                        size.is_finite()
                        and size >= 0
                        and (
                            size == 0
                            or row.get("side") == (
                                "Buy" if str(row["positionIdx"]) == "1"
                                else "Sell"
                            )
                        )
                        for row, size in zip(page_rows, page_sizes)
                    ):
                        break

        cursor = result.get("next_page_cursor")

        if not cursor:
            break

        if cursor in seen_cursors:
            return {
                "ok": False,
                "reason": "positions_read_incomplete",
            }

        seen_cursors.add(cursor)

    long_rows = []
    short_rows = []

    for norm in positions.values():
        if norm["positionIdx"] == 1:
            long_rows.append(norm)
        elif norm["positionIdx"] == 2:
            short_rows.append(norm)

    return {
        "ok": True,
        "symbol": sym,
        "long": long_rows,
        "short": short_rows,
        "source": "bybit_position_list",
        "exchange_time_ms": earliest_exchange_ms(exchange_times),
        "order_writes_disabled": True,
    }



def fetch_open_orders(symbol: str) -> dict[str, Any]:
    om = _load_order_manager()
    sym = symbol.strip().upper()
    rows: list[Any] = []
    seen_ids: set[str] = set()
    exchange_times = []
    if hasattr(om, "fetch_open_orders_direct"):
        for order_filter in ("Order", "StopOrder"):
            cursor = None
            seen_cursors: set[str] = set()
            while True:
                result = om.fetch_open_orders_direct(
                    sym,
                    order_filter=order_filter,
                    include_metadata=True,
                    cursor=cursor,
                )
                if not result.get("ok"):
                    logger.warning(
                        "hlm_open_orders_read_incomplete "
                        "symbol=%s filter=%s transport_ok=False",
                        sym,
                        order_filter,
                    )
                    return {
                        "ok": False,
                        "reason": "open_orders_read_incomplete",
                    }
                exchange_times.append(result.get("exchange_time_ms"))
                for item in result["rows"]:
                    info = item.get("info") if isinstance(item, dict) and item.get("info") else item
                    if not isinstance(info, dict):
                        continue
                    oid = str(info.get("orderId") or "")
                    if oid and oid in seen_ids:
                        continue
                    if oid:
                        seen_ids.add(oid)
                    rows.append(item)

                next_cursor = result.get("next_page_cursor")
                if not next_cursor:
                    break

                if next_cursor in seen_cursors:
                    logger.warning(
                        "hlm_open_orders_cursor_repeated "
                        "symbol=%s filter=%s",
                        sym,
                        order_filter,
                    )
                    return {
                        "ok": False,
                        "reason": "open_orders_read_incomplete",
                    }

                seen_cursors.add(next_cursor)
                cursor = next_cursor
    orders = []
    for item in rows:
        info = item.get("info") if isinstance(item, dict) and item.get("info") else item
        if not isinstance(info, dict):
            continue
        orders.append(
            {
                "orderId": str(info.get("orderId") or ""),
                "orderLinkId": str(info.get("orderLinkId") or ""),
                "symbol": str(info.get("symbol") or "").upper(),
                "side": str(info.get("side") or ""),
                "positionIdx": int(info.get("positionIdx") or 0),
                "orderStatus": str(info.get("orderStatus") or ""),
                "orderType": str(info.get("orderType") or ""),
                "price": info.get("price"),
                "triggerPrice": str(info.get("triggerPrice") or ""),
                "qty": str(info.get("qty") or ""),
                "cumExecQty": str(info.get("cumExecQty") or ""),
                "leavesQty": str(info.get("leavesQty") or ""),
                "updatedTime": info.get("updatedTime"),
                "createTime": info.get("createTime"),
                "reduceOnly": bool(info.get("reduceOnly")),
                "stopOrderType": str(info.get("stopOrderType") or ""),
            }
        )
    exchange_ms = (
        earliest_exchange_ms(exchange_times)
        if len(exchange_times) >= 2
        else None
    )
    return {
        "ok": True,
        "symbol": sym,
        "orders": orders,
        "exchange_time_ms": exchange_ms,
        "order_writes_disabled": True,
    }


def fetch_order_history_readonly(
    symbol: str,
    *,
    order_id: str | None = None,
    order_link_id: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    om = _load_order_manager()
    sym = symbol.strip().upper()
    params: dict[str, str] = {"category": "linear", "symbol": sym, "limit": str(int(limit))}
    if order_id:
        params["orderId"] = str(order_id)
    elif order_link_id:
        params["orderLinkId"] = str(order_link_id)
    res = _signed_get(om, "/v5/order/history", params)
    if not res.get("ok"):
        return {**res, "symbol": sym, "order_writes_disabled": True}
    rows = list((res.get("result") or {}).get("list") or [])
    return {"ok": True, "symbol": sym, "orders": rows, "order_writes_disabled": True}


def fetch_fee_rate(symbol: str) -> dict[str, Any]:
    om = _load_order_manager()
    res = _signed_get(om, "/v5/account/fee-rate", {"category": "linear", "symbol": symbol.strip().upper()})
    if not res.get("ok"):
        return res
    lst = (res.get("result") or {}).get("list") or []
    row = lst[0] if lst else {}
    return {"ok": True, "symbol": symbol.strip().upper(), "fee_rate": row, "order_writes_disabled": True}


def fetch_wallet_balance(account_type: str = "UNIFIED") -> dict[str, Any]:
    om = _load_order_manager()
    res = _signed_get(om, "/v5/account/wallet-balance", {"accountType": account_type})
    return {**res, "order_writes_disabled": True}


def fetch_account_info() -> dict[str, Any]:
    om = _load_order_manager()
    res = _signed_get(om, "/v5/account/info", {})
    if not res.get("ok"):
        return {**res, "order_writes_disabled": True}
    info = (res.get("result") or {})
    mode = info.get("hedgeMode") or info.get("unifiedMarginStatus")
    return {
        "ok": True,
        "account": info,
        "hedge_mode_hint": mode,
        "order_writes_disabled": True,
    }


def private_read_status() -> dict[str, Any]:
    try:
        assert_private_read_allowed()
        return {
            "private_read_enabled": True,
            "hlm_dev_mode": hlm_dev.dev_mode_enabled(),
            "pools_root": str(hlm_dev.resolve_pools_root()),
            "order_execution_disabled": True,
        }
    except HlmPrivateReadBlocked as exc:
        return {
            "private_read_enabled": False,
            "reason": str(exc),
            "order_execution_disabled": True,
        }