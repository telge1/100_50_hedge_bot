"""Map bound chart lines to trading-manager amend / cancel actions."""

from __future__ import annotations

from .constants import (
    HEDGE_ACTION_HEDGE_CLOSE_25,
    HEDGE_ACTION_HEDGE_CLOSE_REST,
    HEDGE_ACTION_HEDGE_OPEN_50,
    HEDGE_ACTION_INITIAL_LONG_TP,
    HEDGE_ACTION_INITIAL_SHORT_TP,
    HEDGE_ACTION_PRIMARY_ENTRY,
    HEDGE_ACTION_RE_HEDGE_50,
)

CHART_LINE_AMEND_ACTION = "chart_line_amend"
CHART_LINE_CANCEL_ACTION = "chart_line_cancel"

_HEDGE_TO_AMEND: dict[str, str] = {
    HEDGE_ACTION_PRIMARY_ENTRY: "ENTRY_LIMIT_AMEND",
    HEDGE_ACTION_HEDGE_OPEN_50: "ORDER_TRIGGER_AMEND",
    HEDGE_ACTION_HEDGE_CLOSE_25: "ORDER_TRIGGER_AMEND",
    HEDGE_ACTION_RE_HEDGE_50: "REHEDGE_QTY_AMEND",
    HEDGE_ACTION_HEDGE_CLOSE_REST: "CLOSE_REST_QTY_AMEND",
    HEDGE_ACTION_INITIAL_LONG_TP: "INITIAL_LONG_TP_TRADING_STOP",
    HEDGE_ACTION_INITIAL_SHORT_TP: "INITIAL_LONG_TP_TRADING_STOP",
}


def amend_action_for_hedge_line(hedge_action: str) -> str | None:
    return _HEDGE_TO_AMEND.get(str(hedge_action or "").strip())


def cancel_action_for_hedge_line(hedge_action: str) -> str | None:
    if hedge_action == HEDGE_ACTION_HEDGE_CLOSE_REST:
        return "CLOSE_REST_CANCEL"
    if hedge_action in (HEDGE_ACTION_HEDGE_OPEN_50, HEDGE_ACTION_RE_HEDGE_50):
        return "OPENING_HEDGE_CANCEL"
    return CHART_LINE_CANCEL_ACTION