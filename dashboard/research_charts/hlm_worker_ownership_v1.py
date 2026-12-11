"""Map WS orderLinkId to setup + ledger action (unknown → quarantine)."""

from __future__ import annotations

import re
from typing import Any

from .hlm_order_ownership_v1 import (
    HLM_SETUP_PREFIX,
    is_compact_hlm_order_link,
    order_belongs_to_setup,
    resolve_tag_for_order_link,
    setup_key_digest,
)
from .hlm_setup_actions_v1 import (
    ALL_ACTIONS,
    HEDGE_CLOSE_25,
    HEDGE_CLOSE_REST,
    HEDGE_FINAL_CLOSE,
    HEDGE_OPEN_50,
    MAIN_LONG_CLOSE,
    MAIN_LONG_OPEN,
    MAIN_SHORT_OPEN,
    RE_HEDGE_50,
)

_TAG_ACTION: dict[str, str] = {
    "main-long-open": MAIN_LONG_OPEN,
    "main-short-open": MAIN_SHORT_OPEN,
    "live-entry": MAIN_LONG_OPEN,
    "hedge-open-50": HEDGE_OPEN_50,
    "hedge-close-25": HEDGE_CLOSE_25,
    "hedge-close-rest": HEDGE_CLOSE_REST,
    "re-hedge-50": RE_HEDGE_50,
    "main-long-close": MAIN_LONG_CLOSE,
    "hedge-final-close": HEDGE_FINAL_CLOSE,
    "long-tp": MAIN_LONG_CLOSE,
    "short-sl": HEDGE_FINAL_CLOSE,
}


def parse_setup_link(order_link_id: str) -> tuple[str | None, str | None]:
    link = str(order_link_id or "").strip()
    if link.startswith(HLM_SETUP_PREFIX + ":"):
        m = re.match(rf"^{re.escape(HLM_SETUP_PREFIX)}:([^:]+):(.+)$", link)
        if m:
            return m.group(1), m.group(2)
        return None, None
    if is_compact_hlm_order_link(link):
        parts = link.split(":")
        if len(parts) >= 3:
            return parts[1], None
    return None, None


def resolve_action_for_link(order_link_id: str, setup_id: str | None) -> str | None:
    if setup_id and not order_belongs_to_setup(order_link_id, setup_id):
        return None
    tag = resolve_tag_for_order_link(str(setup_id or ""), order_link_id)
    if not tag:
        _, legacy_tag = parse_setup_link(order_link_id)
        tag = legacy_tag
    if not tag:
        return None
    action = _TAG_ACTION.get(tag.lower().replace("_", "-"))
    if action and action in ALL_ACTIONS:
        return action
    return None


def classify_event_ownership(
    *,
    order_link_id: str,
    symbol: str,
    active_setups: dict[str, str],
) -> dict[str, Any]:
    sym = symbol.upper()
    setup = active_setups.get(sym)
    sid, tag = parse_setup_link(order_link_id)
    if not sid:
        return {"ownership": "quarantine", "reason": "unknown_order_link", "symbol": sym}
    if setup:
        if is_compact_hlm_order_link(order_link_id):
            if setup_key_digest(setup) != sid:
                return {"ownership": "quarantine", "reason": "setup_mismatch", "symbol": sym, "setup_id": sid}
        elif sid != setup:
            return {"ownership": "quarantine", "reason": "setup_mismatch", "symbol": sym, "setup_id": sid}
    if setup is None:
        return {"ownership": "quarantine", "reason": "no_active_setup", "symbol": sym, "setup_id": sid}
    action = resolve_action_for_link(order_link_id, setup)
    resolved_tag = resolve_tag_for_order_link(setup, order_link_id) or tag
    if not action:
        return {"ownership": "quarantine", "reason": "unknown_tag", "symbol": sym, "setup_id": sid, "tag": resolved_tag}
    return {"ownership": "accepted", "setup_id": setup, "action": action, "tag": resolved_tag, "symbol": sym}