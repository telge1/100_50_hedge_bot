"""P2A — Central Position Authority (legacy import path; canonical body in ``hlm.positions``)."""

from __future__ import annotations

from hlm.positions.confirmed_runtime import (
    clear_position_authority_store,
    ingest_position_hints,
    ingest_rest_reconcile,
    read_position_authority_bundle,
)
from hlm.positions.constants import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    CONFLICTING,
    READ_FAILED,
    SOURCE_HINTS,
    SOURCE_REST,
    STALE,
    UNKNOWN,
)
from hlm.positions.position_trace_port import install_position_trace_port


def _wire_position_trace_port() -> None:
    try:
        from .hlm_execution_trace_v1 import trace_position_authority_decision
        from .hlm_execution_trace_obs_v1 import emit_position_authority_legs
    except Exception:
        return
    install_position_trace_port(
        trace_position_authority_decision=trace_position_authority_decision,
        emit_position_authority_legs=emit_position_authority_legs,
    )


def _wire_reconcile_normalize_trace_port() -> None:
    try:
        from hlm.positions.normalize_trace_port import install_reconcile_normalize_trace_port

        from .hlm_execution_trace_v1 import trace_positions_normalize_step

        install_reconcile_normalize_trace_port(trace_positions_normalize_step=trace_positions_normalize_step)
    except Exception:
        pass


_wire_position_trace_port()
_wire_reconcile_normalize_trace_port()

__all__ = [
    "CONFIRMED_ACTIVE",
    "CONFIRMED_FLAT",
    "CONFLICTING",
    "READ_FAILED",
    "SOURCE_HINTS",
    "SOURCE_REST",
    "STALE",
    "UNKNOWN",
    "clear_position_authority_store",
    "ingest_position_hints",
    "ingest_rest_reconcile",
    "read_position_authority_bundle",
]