"""Typed trading commands aligned with ``hlm_trade_coordinator_v1`` ACTION_* constants."""

from __future__ import annotations

from enum import StrEnum
from typing import Final, FrozenSet


class TradingCommand(StrEnum):
    WAIT = "WAIT"
    MAIN_LONG_OPEN = "MAIN_LONG_OPEN"
    MAIN_SHORT_OPEN = "MAIN_SHORT_OPEN"
    HEDGE_OPEN_50 = "HEDGE_OPEN_50"
    HEDGE_CLOSE_25 = "HEDGE_CLOSE_25"
    RE_HEDGE_50 = "RE_HEDGE_50"
    HEDGE_CLOSE_REST = "HEDGE_CLOSE_REST"
    OPENING_HEDGE_CANCEL = "OPENING_HEDGE_CANCEL"
    REHEDGE_QTY_AMEND = "REHEDGE_QTY_AMEND"
    CLOSE_REST_CANCEL = "CLOSE_REST_CANCEL"
    ENTRY_LIMIT_AMEND = "ENTRY_LIMIT_AMEND"
    ORDER_TRIGGER_AMEND = "ORDER_TRIGGER_AMEND"
    DYNAMIC_BE_EXIT_SYNC = "DYNAMIC_BE_EXIT_SYNC"
    INITIAL_LONG_TP_SYNC = "INITIAL_LONG_TP_SYNC"
    INITIAL_LONG_TP_SETUP_COMPLETION = "INITIAL_LONG_TP_SETUP_COMPLETION"
    TRADE_EXIT_ORDER_CLEANUP = "TRADE_EXIT_ORDER_CLEANUP"
    DL007_SHORT_REMAINDER = "DL007_SHORT_REMAINDER"
    CLOSE_REST_QTY_AMEND = "CLOSE_REST_QTY_AMEND"


EXCHANGE_WRITE_COMMANDS: Final[FrozenSet[TradingCommand]] = frozenset(
    {
        TradingCommand.MAIN_LONG_OPEN,
        TradingCommand.MAIN_SHORT_OPEN,
        TradingCommand.HEDGE_OPEN_50,
        TradingCommand.HEDGE_CLOSE_25,
        TradingCommand.RE_HEDGE_50,
        TradingCommand.HEDGE_CLOSE_REST,
        TradingCommand.OPENING_HEDGE_CANCEL,
        TradingCommand.REHEDGE_QTY_AMEND,
        TradingCommand.CLOSE_REST_CANCEL,
        TradingCommand.ENTRY_LIMIT_AMEND,
        TradingCommand.ORDER_TRIGGER_AMEND,
        TradingCommand.DYNAMIC_BE_EXIT_SYNC,
        TradingCommand.INITIAL_LONG_TP_SYNC,
        TradingCommand.INITIAL_LONG_TP_SETUP_COMPLETION,
        TradingCommand.TRADE_EXIT_ORDER_CLEANUP,
        TradingCommand.DL007_SHORT_REMAINDER,
        TradingCommand.CLOSE_REST_QTY_AMEND,
    }
)

AMEND_WRITE_COMMANDS: Final[FrozenSet[TradingCommand]] = frozenset(
    {
        TradingCommand.ENTRY_LIMIT_AMEND,
        TradingCommand.ORDER_TRIGGER_AMEND,
        TradingCommand.REHEDGE_QTY_AMEND,
        TradingCommand.CLOSE_REST_QTY_AMEND,
    }
)


def command_may_exchange_write(cmd: TradingCommand | str) -> bool:
    try:
        resolved = TradingCommand(str(cmd))
    except ValueError:
        return False
    return resolved in EXCHANGE_WRITE_COMMANDS