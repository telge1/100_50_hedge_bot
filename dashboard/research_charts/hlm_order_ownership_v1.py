"""Setup-scoped order ownership (C4) — reconcile filter, no cancel."""

from __future__ import annotations

import hashlib
import re
from typing import Any

HLM_SETUP_PREFIX = "hlm-setup"
BYBIT_ORDER_LINK_ID_MAX_LEN = 36
HLM_COMPACT_PREFIX = "h"


def setup_key_digest(setup_id: str) -> str:
    sid = str(setup_id or "").strip().replace("-live", "")
    return hashlib.sha256(sid.encode("utf-8")).hexdigest()[:8]


def tag_digest(tag: str, *, generation: int = 1) -> str:
    raw = f"{str(tag or '').strip()}|g{int(generation)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]


_KNOWN_EXCHANGE_TAGS: tuple[str, ...] = (
    "main-long-open",
    "main-short-open",
    "hedge-open-50",
    "hedge-close-25",
    "hedge-close-rest",
    "re-hedge-50",
    "main-long-close",
    "hedge-final-close",
    "long-tp",
    "short-sl",
    "emergency-hedge",
    "emergency-close-long",
    "emergency-close-short",
    "dl006-long-close",
    "dl006-short-close",
    "live-entry",
)


def resolve_tag_for_order_link(setup_id: str, order_link_id: str) -> str | None:
    link = str(order_link_id or "").strip()
    sid = str(setup_id or "").strip().replace("-live", "")
    if link.startswith(f"{HLM_SETUP_PREFIX}:{sid}:"):
        return link.split(":", 2)[2]
    if not is_compact_hlm_order_link(link):
        return None
    if not order_belongs_to_setup(link, sid):
        return None
    gen_hint = 1
    m = re.search(r":g(\d+)$", link, re.I)
    if m:
        try:
            gen_hint = int(m.group(1))
        except ValueError:
            gen_hint = 1
    gens_to_try: list[int] = [gen_hint]
    for g in range(1, 32):
        if g not in gens_to_try:
            gens_to_try.append(g)
    for gen in gens_to_try:
        for tag in _KNOWN_EXCHANGE_TAGS:
            if compact_order_link_id(sid, tag, generation=gen) == link:
                return tag
        for tag in (f"hline-live-entry-g{gen}", "live-entry"):
            if compact_order_link_id(sid, tag, generation=gen) == link:
                return tag
    return None


def compact_order_link_id(setup_id: str, tag: str, *, generation: int = 1) -> str:
    sk = setup_key_digest(setup_id)
    tk = tag_digest(tag, generation=generation)
    if generation > 1:
        link = f"{HLM_COMPACT_PREFIX}:{sk}:{tk}:g{generation}"
    else:
        link = f"{HLM_COMPACT_PREFIX}:{sk}:{tk}"
    if len(link) > BYBIT_ORDER_LINK_ID_MAX_LEN:
        raise ValueError("compact orderLinkId exceeds Bybit limit")
    return link


def setup_order_link_id(setup_id: str, tag: str, *, generation: int = 1) -> str:
    """Deterministic Bybit orderLinkId (≤36 chars) with setup ownership via digest."""
    return compact_order_link_id(setup_id, tag, generation=generation)


def is_compact_hlm_order_link(order_link_id: str) -> bool:
    link = str(order_link_id or "").strip()
    return link.startswith(f"{HLM_COMPACT_PREFIX}:") and len(link) <= BYBIT_ORDER_LINK_ID_MAX_LEN


def order_belongs_to_setup(order_link_id: str, setup_id: str) -> bool:
    link = str(order_link_id or "").strip()
    sid = str(setup_id or "").strip().replace("-live", "")
    if not link or not sid:
        return False
    needle = f"{HLM_SETUP_PREFIX}:{sid}:"
    if link.startswith(needle) or f":{sid}:" in link:
        return True
    if is_compact_hlm_order_link(link):
        parts = link.split(":")
        if len(parts) >= 3 and parts[1] == setup_key_digest(sid):
            return True
    return False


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