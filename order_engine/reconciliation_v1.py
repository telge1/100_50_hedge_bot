"""Read-only exchange queries via canonical OM."""

from __future__ import annotations

from typing import Any

from .canonical import BybitOrderManager


def fetch_open_orders(om: BybitOrderManager, symbol: str) -> dict[str, Any]:
    rows = om.fetch_open_orders(symbol=symbol) or []
    return {"ok": True, "endpoint": "GET /v5/order/realtime", "count": len(rows), "orders": rows}


def fetch_positions(om: BybitOrderManager, symbol: str) -> dict[str, Any]:
    rows = om.fetch_positions(symbol=symbol) or []
    return {"ok": True, "endpoint": "GET /v5/position/list", "count": len(rows), "positions": rows}


def fetch_order_history(om: BybitOrderManager, symbol: str, *, limit: int = 20) -> dict[str, Any]:
    rows = om.fetch_order_history(symbol=symbol, limit=limit) or []
    return {"ok": True, "endpoint": "GET /v5/order/history", "count": len(rows), "history": rows}


def wallet_readiness(om: BybitOrderManager, coin: str = "USDT") -> dict[str, Any]:
    bal, err = om.fetch_wallet_balance(coin=coin)
    return {
        "ok": bal is not None,
        "endpoint": "GET /v5/account/wallet-balance",
        "balance": bal,
        "error": err,
    }