"""Map coordinator action strings to strategy families (reference only in 3e.1)."""

from __future__ import annotations

_ACTION_TO_FAMILY: dict[str, str] = {
    "MAIN_LONG_OPEN": "F0",
    "MAIN_SHORT_OPEN": "F0",
    "HEDGE_OPEN_50": "F1",
    "HEDGE_CLOSE_25": "F2",
    "RE_HEDGE_50": "F4",
    "HEDGE_CLOSE_REST": "close_rest",
    "CLOSE_REST_QTY_AMEND": "close_rest",
    "CLOSE_REST_CANCEL": "close_rest",
    "REHEDGE_QTY_AMEND": "F4",
    "DYNAMIC_BE_EXIT_SYNC": "dynamic_be",
    "DL007_SHORT_REMAINDER": "G1",
    "ORDER_TRIGGER_AMEND": "operator_trigger",
    "ENTRY_LIMIT_AMEND": "F0",
}


def strategy_family_for_action(action: str) -> str | None:
    return _ACTION_TO_FAMILY.get(action)