"""Accounting-side fee policy helpers (execution actions only)."""

from __future__ import annotations

from .actions import (
    HEDGE_CLOSE_25,
    HEDGE_CLOSE_REST,
    HEDGE_FINAL_CLOSE,
    HEDGE_OPEN_50,
    MAIN_LONG_CLOSE,
    MAIN_LONG_OPEN,
    MAIN_SHORT_CLOSE,
    MAIN_SHORT_OPEN,
    RE_HEDGE_50,
)

_ACCOUNTED_FILL_ACTIONS = frozenset(
    {
        MAIN_LONG_OPEN,
        MAIN_SHORT_OPEN,
        HEDGE_OPEN_50,
        HEDGE_CLOSE_25,
        HEDGE_CLOSE_REST,
        RE_HEDGE_50,
        MAIN_LONG_CLOSE,
        MAIN_SHORT_CLOSE,
        HEDGE_FINAL_CLOSE,
    }
)


def is_accounted_fill_action(action: str) -> bool:
    """True for executed open/close fills; amendments/cancels are not ledger actions."""
    return action in _ACCOUNTED_FILL_ACTIONS