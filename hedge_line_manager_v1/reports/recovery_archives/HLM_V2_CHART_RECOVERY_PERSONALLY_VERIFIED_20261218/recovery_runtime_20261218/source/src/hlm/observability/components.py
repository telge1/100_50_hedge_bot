"""Registered HLM V2 component identifiers for log routing."""

from __future__ import annotations

from enum import Enum


class ComponentId(str, Enum):
    GLOBAL = "global"
    GLOBAL_ERROR = "global_error"
    TRADING_MANAGER = "trading_manager"
    STATE_MACHINE = "state_machine"
    STRATEGY_BREAK_EVEN = "strategy_break_even"
    STRATEGY_HEDGE = "strategy_hedge"
    STRATEGY_PARTIAL_TP = "strategy_partial_tp"
    STRATEGY_ENTRY = "strategy_entry"
    STRATEGY_CLOSE_REST = "strategy_close_rest"
    STRATEGY_REHEDGE = "strategy_rehedge"
    WEBSOCKET_PUBLIC = "websocket_public"
    WEBSOCKET_PRIVATE = "websocket_private"
    REST_ADAPTER = "rest_adapter"
    ORDER_EXECUTION = "order_execution"
    POSITION_AUTHORITY = "position_authority"
    ACCOUNTING = "accounting"
    RECONCILIATION = "reconciliation"
    PERSISTENCE = "persistence"
    CHART = "chart"
    PREVIEW = "preview"
    SAFETY = "safety"
    EXECUTION_TRACE_BRIDGE = "execution_trace_bridge"