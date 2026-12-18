"""Confirmed fill / lifecycle events for automatic chart projections."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ConfirmedFillKind(str, Enum):
    PRIMARY_ENTRY_FILL = "primary_entry_fill"
    HEDGE_OPEN_FILL = "hedge_open_fill"
    PARTIAL_TP_FILL = "partial_tp_fill"
    CLOSE_REST_FILL = "close_rest_fill"
    RE_HEDGE_FILL = "re_hedge_fill"
    DYNAMIC_BE_RECALC = "dynamic_be_recalc"
    FINAL_EXIT_FILL = "final_exit_fill"


@dataclass(frozen=True, slots=True)
class ConfirmedFillEvent:
    kind: ConfirmedFillKind
    correlation_id: str
    trade_generation: int
    live_setup_id: str
    fill_seq: int = 0
    executed_price: str | None = None
    executed_qty: str | None = None
    order_id: str | None = None
    live_line_ref: str | None = None
    order_link_id: str | None = None
    signed_close_rest_offset_pct: str | None = None
    rehedge_cycle_gen: int | None = None