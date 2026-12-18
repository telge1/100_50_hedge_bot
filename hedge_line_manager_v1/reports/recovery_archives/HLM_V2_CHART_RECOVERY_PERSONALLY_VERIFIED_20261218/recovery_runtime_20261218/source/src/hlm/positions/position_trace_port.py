"""Optional execution-trace hooks for position authority (wired from dashboard shim)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

TraceHook = Callable[..., None]


@dataclass
class PositionAuthorityTracePort:
    trace_position_authority_decision: TraceHook | None = None
    emit_position_authority_legs: TraceHook | None = None
    extras: dict[str, Any] = field(default_factory=dict)


_PORT = PositionAuthorityTracePort()


def position_trace_port() -> PositionAuthorityTracePort:
    return _PORT


def install_position_trace_port(
    *,
    trace_position_authority_decision: TraceHook | None = None,
    emit_position_authority_legs: TraceHook | None = None,
    **extras: Any,
) -> None:
    global _PORT
    if trace_position_authority_decision is not None:
        _PORT.trace_position_authority_decision = trace_position_authority_decision
    if emit_position_authority_legs is not None:
        _PORT.emit_position_authority_legs = emit_position_authority_legs
    if extras:
        _PORT.extras.update(extras)


def emit_position_authority_trace(
    *,
    bundle: dict[str, Any],
    previous: dict[str, Any] | None,
    incoming: Any,
) -> None:
    port = position_trace_port()
    if port.trace_position_authority_decision is not None:
        try:
            port.trace_position_authority_decision(
                bundle=bundle,
                previous_confirmed=previous,
                incoming=incoming,
            )
        except Exception:
            pass
    if port.emit_position_authority_legs is not None:
        try:
            port.emit_position_authority_legs(bundle=bundle, previous=previous, incoming=incoming)
        except Exception:
            pass