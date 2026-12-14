"""Coordinator direction gates (LONG/SHORT primary contracts)."""

from __future__ import annotations

from typing import Any

from hlm.core.state_machine.session_primary_side import primary_side_from_session_doc

_SHORT_PRIMARY_BLOCKED_COORDINATOR_ACTIONS = frozenset(
    {
        "DYNAMIC_BE_EXIT_SYNC",
        "INITIAL_LONG_TP_SYNC",
        "INITIAL_LONG_TP_SETUP_COMPLETION",
        "DL007_SHORT_REMAINDER",
        "TRADE_EXIT_ORDER_CLEANUP",
        "ENTRY_LIMIT_AMEND",
        "OPENING_HEDGE_CANCEL",
    }
)


def is_short_primary_doc(doc: dict[str, Any] | None) -> bool:
    if not doc:
        return False
    return primary_side_from_session_doc(doc) == "short"


def short_primary_unsupported_coordinator_action(action: str) -> bool:
    return str(action or "") in _SHORT_PRIMARY_BLOCKED_COORDINATOR_ACTIONS