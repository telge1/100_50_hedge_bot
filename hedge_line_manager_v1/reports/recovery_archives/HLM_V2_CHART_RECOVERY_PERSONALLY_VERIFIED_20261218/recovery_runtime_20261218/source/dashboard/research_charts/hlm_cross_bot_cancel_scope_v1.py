"""HLM ↔ MLB/MSB cancel scope — shared pure rules (tests + dashboard)."""

from __future__ import annotations

from typing import Any

from .hlm_order_ownership_v1 import HLM_SETUP_PREFIX, is_compact_hlm_order_link, order_belongs_to_setup


def is_hlm_order_link(order_link_id: str | None) -> bool:
    link = str(order_link_id or "").strip()
    return link.startswith(HLM_SETUP_PREFIX + ":") or is_compact_hlm_order_link(link)


def hlm_cancel_candidates(
    orders: list[dict[str, Any]],
    *,
    setup_id: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """HLM may cancel only setup-scoped orders."""
    allowed: list[dict[str, Any]] = []
    blocked_foreign: list[dict[str, Any]] = []
    for row in orders:
        link = str(row.get("orderLinkId") or row.get("order_link_id") or "")
        if order_belongs_to_setup(link, setup_id):
            allowed.append(row)
        else:
            blocked_foreign.append(row)
    return allowed, blocked_foreign


def bot_safety_cancel_candidates(
    orders: list[dict[str, Any]],
    *,
    preserve_hlm: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Bot safety may cancel non-HLM orders when HLM is active on symbol."""
    to_cancel: list[dict[str, Any]] = []
    preserved: list[dict[str, Any]] = []
    for row in orders:
        link = str(row.get("orderLinkId") or row.get("order_link_id") or "")
        if preserve_hlm and is_hlm_order_link(link):
            preserved.append(row)
        else:
            to_cancel.append(row)
    return to_cancel, preserved