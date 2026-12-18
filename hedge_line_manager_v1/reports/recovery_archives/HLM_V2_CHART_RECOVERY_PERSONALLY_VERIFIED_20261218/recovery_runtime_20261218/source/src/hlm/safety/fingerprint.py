"""Immutable request fingerprint for credential binding (Phase 3a.4)."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def _digest(parts: dict[str, Any]) -> str:
    payload = json.dumps(parts, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def fingerprint_create(
    *,
    symbol: str,
    side: str,
    position_idx: int,
    qty: str,
    order_type: str,
    reduce_only: bool,
    price: str | None = None,
    trigger_price: str | None = None,
    trigger_direction: int | None = None,
    order_link_id: str | None = None,
) -> str:
    return _digest(
        {
            "kind": "create",
            "symbol": symbol.upper(),
            "side": side,
            "position_idx": position_idx,
            "qty": str(qty),
            "order_type": order_type,
            "reduce_only": reduce_only,
            "price": price,
            "trigger_price": trigger_price,
            "trigger_direction": trigger_direction,
            "order_link_id": order_link_id,
        }
    )


def fingerprint_amend(
    *,
    symbol: str,
    order_id: str,
    price: str | None = None,
    qty: str | None = None,
    trigger_price: str | None = None,
) -> str:
    return _digest(
        {
            "kind": "amend",
            "symbol": symbol.upper(),
            "order_id": order_id,
            "price": price,
            "qty": qty,
            "trigger_price": trigger_price,
        }
    )


def fingerprint_trading_stop(
    *,
    symbol: str,
    position_idx: int,
    take_profit: str | None = None,
    stop_loss: str | None = None,
) -> str:
    return _digest(
        {
            "kind": "trading_stop",
            "symbol": symbol.upper(),
            "position_idx": position_idx,
            "take_profit": take_profit,
            "stop_loss": stop_loss,
        }
    )


def fingerprint_cancel(*, symbol: str, order_id: str | None) -> str:
    return _digest({"kind": "cancel", "symbol": symbol.upper(), "order_id": order_id or ""})