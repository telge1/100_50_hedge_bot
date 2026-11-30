"""HLM Phase C — private Bybit REST reads (fail-closed, no writes)."""

from __future__ import annotations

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
    if not hlm_dev.dev_mode_enabled():
        raise HlmPrivateReadBlocked("private read requires HLM_DEV_MODE=1")
    if os.environ.get("HLM_PRIVATE_READ_ENABLED", "").strip() != "1":
        raise HlmPrivateReadBlocked("private read requires HLM_PRIVATE_READ_ENABLED=1")
    hlm_dev.assert_orders_sandbox()
    _ensure_pools_path()
    from research.manual_long_box_live_sync_v1.order_settings.config import load_dotenv_chain

    load_dotenv_chain()
    if not os.environ.get("BYBIT_API_KEY", "").strip() or not os.environ.get("BYBIT_API_SECRET", "").strip():
        raise HlmPrivateReadBlocked("BYBIT credentials missing (env via pools order_settings)")


def _ensure_pools_path() -> None:
    root = str(hlm_dev.resolve_pools_root().resolve())
    while root in sys.path:
        sys.path.remove(root)
    sys.path.insert(0, root)


def _load_order_manager():
    assert_private_read_allowed()
    _ensure_pools_path()
    from research.manual_long_box_live_sync_v1.order_settings.config import load_settings
    from research.manual_long_box_live_sync_v1.order_settings.credentials import build_order_manager

    settings = load_settings()
    return build_order_manager(settings, require_armed=False)


def _signed_get(om, path: str, params: dict[str, str]) -> dict[str, Any]:
    import requests

    recv_window = "20000"
    sorted_params = sorted((k, str(v)) for k, v in params.items() if v is not None)
    query_parts = [
        f"{urllib.parse.quote(k, safe='')}={urllib.parse.quote(v, safe='')}" for k, v in sorted_params
    ]
    query_string = "&".join(query_parts)
    timestamp = str(int(time.time() * 1000))
    payload = f"{timestamp}{om.api_key}{recv_window}{query_string}".encode("utf-8")
    signature = hmac.new(om.secret_key.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    headers = {
        "X-BAPI-API-KEY": om.api_key,
        "X-BAPI-TIMESTAMP": timestamp,
        "X-BAPI-RECV-WINDOW": recv_window,
        "X-BAPI-SIGN": signature,
    }
    url = f"{om.base_url.rstrip('/')}{path}"
    resp = requests.get(url, headers=headers, params=params, timeout=(2, 10))
    data = resp.json()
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
        "seq": raw.get("seq"),
    }


def fetch_positions(symbol: str) -> dict[str, Any]:
    om = _load_order_manager()
    raw = om.fetch_positions_direct(symbol=symbol.strip().upper())
    long_rows = []
    short_rows = []
    for row in raw or []:
        info = row.get("info") or row
        norm = _normalize_position_row(info if isinstance(info, dict) else row)
        idx = int(norm["positionIdx"])
        if idx == 1:
            long_rows.append(norm)
        elif idx == 2:
            short_rows.append(norm)
    return {
        "ok": True,
        "symbol": symbol.strip().upper(),
        "long": long_rows,
        "short": short_rows,
        "source": "bybit_position_list",
        "order_writes_disabled": True,
    }


def fetch_open_orders(symbol: str) -> dict[str, Any]:
    om = _load_order_manager()
    sym = symbol.strip().upper()
    rows: list[Any] = []
    seen_ids: set[str] = set()
    if hasattr(om, "fetch_open_orders_direct"):
        for order_filter in ("Order", "StopOrder"):
            part = om.fetch_open_orders_direct(sym, order_filter=order_filter) or []
            for item in part:
                info = item.get("info") if isinstance(item, dict) and item.get("info") else item
                if not isinstance(info, dict):
                    continue
                oid = str(info.get("orderId") or "")
                if oid and oid in seen_ids:
                    continue
                if oid:
                    seen_ids.add(oid)
                rows.append(item)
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
                "triggerPrice": str(info.get("triggerPrice") or ""),
                "qty": str(info.get("qty") or ""),
                "cumExecQty": str(info.get("cumExecQty") or ""),
                "leavesQty": str(info.get("leavesQty") or ""),
                "reduceOnly": bool(info.get("reduceOnly")),
                "stopOrderType": str(info.get("stopOrderType") or ""),
            }
        )
    return {"ok": True, "symbol": sym, "orders": orders, "order_writes_disabled": True}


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