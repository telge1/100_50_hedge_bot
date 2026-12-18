"""Fill action labels — parity with ``hlm_setup_actions_v1`` / worker replay."""

from __future__ import annotations

MAIN_LONG_OPEN = "MAIN_LONG_OPEN"
MAIN_SHORT_OPEN = "MAIN_SHORT_OPEN"
HEDGE_OPEN_50 = "HEDGE_OPEN_50"
HEDGE_CLOSE_25 = "HEDGE_CLOSE_25"
HEDGE_CLOSE_REST = "HEDGE_CLOSE_REST"
RE_HEDGE_50 = "RE_HEDGE_50"
MAIN_LONG_CLOSE = "MAIN_LONG_CLOSE"
HEDGE_FINAL_CLOSE = "HEDGE_FINAL_CLOSE"

ALL_FILL_ACTIONS = frozenset(
    {
        MAIN_LONG_OPEN,
        MAIN_SHORT_OPEN,
        HEDGE_OPEN_50,
        HEDGE_CLOSE_25,
        HEDGE_CLOSE_REST,
        RE_HEDGE_50,
        MAIN_LONG_CLOSE,
        HEDGE_FINAL_CLOSE,
    }
)