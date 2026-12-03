"""Selective Bybit cancel — preserve HLM setup orders (P6 ownership gate)."""

from __future__ import annotations

from typing import Any, Mapping

HLM_ORDER_LINK_PREFIX = "hlm-setup:"


def is_hlm_managed_order_link(order_link_id: str | None) -> bool:
    link = str(order_link_id or "").strip()
    if link.startswith(HLM_ORDER_LINK_PREFIX):
        return True
    if link.startswith("h:") and len(link) <= 36:
        return True
    return False


def partition_open_orders(
    orders: list[Mapping[str, Any]],
) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    to_cancel: list[Mapping[str, Any]] = []
    preserved_hlm: list[Mapping[str, Any]] = []
    for row in orders:
        link = str(row.get("orderLinkId") or row.get("order_link_id") or "")
        if is_hlm_managed_order_link(link):
            preserved_hlm.append(row)
        else:
            to_cancel.append(row)
    return to_cancel, preserved_hlm


def cancel_open_orders_preserving_hlm(
    order_manager: Any,
    *,
    symbol: str,
    category: str = "linear",
) -> dict[str, Any]:
    """Cancel bot-scope orders only; never Bybit cancel-all when HLM orders must stay."""
    orders = order_manager.fetch_open_orders(symbol=symbol, category=category) or []
    to_cancel, preserved_hlm = partition_open_orders(list(orders))
    cancelled_ids: list[str] = []
    failed_ids: list[str] = []
    for row in to_cancel:
        oid = str(row.get("orderId") or row.get("order_id") or "")
        if not oid:
            continue
        try:
            ok = order_manager.cancel_order(oid, symbol=symbol, category=category)
            if ok:
                cancelled_ids.append(oid)
            else:
                failed_ids.append(oid)
        except Exception:
            failed_ids.append(oid)
    return {
        "ok": not failed_ids,
        "mode": "selective_preserve_hlm",
        "symbol": symbol.upper(),
        "cancelled_count": len(cancelled_ids),
        "preserved_hlm_count": len(preserved_hlm),
        "cancelled_ids": cancelled_ids,
        "failed_ids": failed_ids,
        "preserved_hlm_links": [
            str(r.get("orderLinkId") or "") for r in preserved_hlm if r.get("orderLinkId")
        ],
    }


def cancel_symbol_orders_for_bot_safety(
    order_manager: Any,
    *,
    symbol: str,
    category: str = "linear",
) -> bool | dict[str, Any]:
    """Watchdog/strategy entry: selective cancel when HLM is live on symbol."""
    from .hlm_symbol_execution_guard_v1 import hlm_live_active_for_symbol

    if hlm_live_active_for_symbol(symbol):
        return cancel_open_orders_preserving_hlm(order_manager, symbol=symbol, category=category)
    return bool(order_manager.cancel_all_orders(symbol=symbol, category=category))