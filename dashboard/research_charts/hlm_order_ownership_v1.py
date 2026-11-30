"""Setup-scoped order ownership (C4) — reconcile filter, no cancel."""

from __future__ import annotations

from typing import Any

HLM_SETUP_PREFIX = "hlm-setup"


def setup_order_link_id(setup_id: str, tag: str) -> str:
    sid = str(setup_id or "").strip()
    return f"{HLM_SETUP_PREFIX}:{sid}:{tag}"


def order_belongs_to_setup(order_link_id: str, setup_id: str) -> bool:
    link = str(order_link_id or "").strip()
    sid = str(setup_id or "").strip()
    if not link or not sid:
        return False
    needle = f"{HLM_SETUP_PREFIX}:{sid}:"
    return link.startswith(needle) or f":{sid}:" in link


def filter_setup_orders(orders: list[dict[str, Any]], setup_id: str) -> list[dict[str, Any]]:
    out = []
    for row in orders:
        if order_belongs_to_setup(str(row.get("orderLinkId") or ""), setup_id):
            out.append(row)
    return out


def zombie_candidates(
    orders: list[dict[str, Any]],
    setup_id: str,
    *,
    known_order_ids: set[str],
) -> list[dict[str, Any]]:
    """Orders owned by setup but not present in local exit/hedge book."""
    zombies = []
    for row in filter_setup_orders(orders, setup_id):
        oid = str(row.get("orderId") or "")
        if oid and oid not in known_order_ids:
            zombies.append(row)
    return zombies