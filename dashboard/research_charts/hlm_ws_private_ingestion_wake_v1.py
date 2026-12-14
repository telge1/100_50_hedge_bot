"""Backward-compatible bridge — canonical body in ``hlm.exchange.bybit.websocket.private.wake_scheduling``."""

from __future__ import annotations

from hlm.exchange.bybit.websocket.private.wake_scheduling import (
    INGESTION_WAKE_SOURCE,
    LIFECYCLE_FOLLOWUP_SOURCE,
    finish_ingestion_wake_cycle,
    is_private_ingestion_topic,
    is_ws_lifecycle_followup_wake,
    is_ws_private_ingestion_wake,
    mark_ingestion_wake_consumed,
    note_ingestion_wake_lock_busy,
    owned_sessions_for_message,
    private_ws_message_symbol,
    reset_ingestion_wake_state_for_tests,
    schedule_lifecycle_followup_wake,
    schedule_private_ws_ingestion_wake,
    schedule_private_ws_ingestion_wakes_for_message,
)

from .hlm_private_websocket_runtime_shim_v1 import _wire_private_websocket_runtime_ports

_wire_private_websocket_runtime_ports()

__all__ = [
    "INGESTION_WAKE_SOURCE",
    "LIFECYCLE_FOLLOWUP_SOURCE",
    "finish_ingestion_wake_cycle",
    "is_private_ingestion_topic",
    "is_ws_lifecycle_followup_wake",
    "is_ws_private_ingestion_wake",
    "mark_ingestion_wake_consumed",
    "note_ingestion_wake_lock_busy",
    "owned_sessions_for_message",
    "private_ws_message_symbol",
    "reset_ingestion_wake_state_for_tests",
    "schedule_lifecycle_followup_wake",
    "schedule_private_ws_ingestion_wake",
    "schedule_private_ws_ingestion_wakes_for_message",
]