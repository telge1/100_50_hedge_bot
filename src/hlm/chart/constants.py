"""Chart hedge_action strings — parity with legacy preview ``action_lines``."""

from __future__ import annotations

from enum import Enum

HEDGE_ACTION_PRIMARY_ENTRY = "primary_entry"
HEDGE_ACTION_INITIAL_LONG_TP = "initial_long_tp"
HEDGE_ACTION_INITIAL_SHORT_TP = "initial_short_tp"
HEDGE_ACTION_HEDGE_OPEN_50 = "hedge_open_50"
HEDGE_ACTION_HEDGE_CLOSE_25 = "hedge_close_25"
HEDGE_ACTION_RE_HEDGE_50 = "re_hedge_50"
HEDGE_ACTION_HEDGE_CLOSE_REST = "hedge_close_rest"
HEDGE_ACTION_DYNAMIC_BE = "dynamic_be_exit_sync"

OPERATOR_EDITABLE_HEDGE_ACTIONS = frozenset(
    {
        HEDGE_ACTION_PRIMARY_ENTRY,
        HEDGE_ACTION_HEDGE_OPEN_50,
        HEDGE_ACTION_HEDGE_CLOSE_25,
        HEDGE_ACTION_RE_HEDGE_50,
        HEDGE_ACTION_HEDGE_CLOSE_REST,
    }
)

CALCULATED_LINE_IDENTIFIERS = frozenset(
    {
        HEDGE_ACTION_DYNAMIC_BE,
        HEDGE_ACTION_INITIAL_LONG_TP,
        HEDGE_ACTION_INITIAL_SHORT_TP,
    }
)


class ChartLineKind(str, Enum):
    """Canonical chart line families (mirrored LONG / SHORT primary)."""

    PRIMARY_ENTRY = "primary_entry"
    INITIAL_TP = "initial_tp"
    HEDGE_OPEN = "hedge_open"
    PARTIAL_TP = "partial_tp"
    RE_HEDGE = "re_hedge"
    CLOSE_REST = "close_rest"
    DYNAMIC_BE = "dynamic_be"


HEDGE_ACTION_BY_KIND: dict[ChartLineKind, str] = {
    ChartLineKind.PRIMARY_ENTRY: HEDGE_ACTION_PRIMARY_ENTRY,
    ChartLineKind.INITIAL_TP: HEDGE_ACTION_INITIAL_LONG_TP,
    ChartLineKind.HEDGE_OPEN: HEDGE_ACTION_HEDGE_OPEN_50,
    ChartLineKind.PARTIAL_TP: HEDGE_ACTION_HEDGE_CLOSE_25,
    ChartLineKind.RE_HEDGE: HEDGE_ACTION_RE_HEDGE_50,
    ChartLineKind.CLOSE_REST: HEDGE_ACTION_HEDGE_CLOSE_REST,
    ChartLineKind.DYNAMIC_BE: HEDGE_ACTION_DYNAMIC_BE,
}

KIND_BY_HEDGE_ACTION: dict[str, ChartLineKind] = {
    HEDGE_ACTION_PRIMARY_ENTRY: ChartLineKind.PRIMARY_ENTRY,
    HEDGE_ACTION_INITIAL_LONG_TP: ChartLineKind.INITIAL_TP,
    HEDGE_ACTION_HEDGE_OPEN_50: ChartLineKind.HEDGE_OPEN,
    HEDGE_ACTION_HEDGE_CLOSE_25: ChartLineKind.PARTIAL_TP,
    HEDGE_ACTION_RE_HEDGE_50: ChartLineKind.RE_HEDGE,
    HEDGE_ACTION_HEDGE_CLOSE_REST: ChartLineKind.CLOSE_REST,
    HEDGE_ACTION_DYNAMIC_BE: ChartLineKind.DYNAMIC_BE,
}
