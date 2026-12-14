"""Backward-compatible bridge — canonical body in ``hlm.exchange.bybit.websocket.private.entry_fill_match``."""

from __future__ import annotations

from hlm.exchange.bybit.websocket.private.entry_fill_match import (
    EntryFillAccumulator,
    analyze_ws_message_for_sessions,
    match_execution_to_owned_session,
    parse_link_generation,
    reset_entry_fill_accumulators,
)

from .hlm_private_websocket_runtime_shim_v1 import _wire_private_websocket_runtime_ports

_wire_private_websocket_runtime_ports()

__all__ = [
    "EntryFillAccumulator",
    "analyze_ws_message_for_sessions",
    "match_execution_to_owned_session",
    "parse_link_generation",
    "reset_entry_fill_accumulators",
]