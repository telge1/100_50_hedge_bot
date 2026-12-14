"""Injectable execution hooks (trace, hedge-cancel helpers, exchange error sanitize)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

SanitizeExchangeError = Callable[[dict[str, Any]], dict[str, Any] | None]
PlanOpenHedgeCancels = Callable[..., dict[str, Any]]
TracePositionCancelAssessment = Callable[..., None]


@dataclass
class ExecutionRuntimePorts:
    sanitize_exchange_error: SanitizeExchangeError | None = None
    plan_open_hedge_cancels: PlanOpenHedgeCancels | None = None
    live_entry_ref: str | None = None
    trace_position_cancel_assessment: TracePositionCancelAssessment | None = None
    extras: dict[str, Any] = field(default_factory=dict)


_PORTS = ExecutionRuntimePorts()


def execution_runtime_ports() -> ExecutionRuntimePorts:
    return _PORTS


def install_execution_runtime_ports(
    *,
    sanitize_exchange_error: SanitizeExchangeError | None = None,
    plan_open_hedge_cancels: PlanOpenHedgeCancels | None = None,
    live_entry_ref: str | None = None,
    trace_position_cancel_assessment: TracePositionCancelAssessment | None = None,
    **extras: Any,
) -> None:
    global _PORTS
    if sanitize_exchange_error is not None:
        _PORTS.sanitize_exchange_error = sanitize_exchange_error
    if plan_open_hedge_cancels is not None:
        _PORTS.plan_open_hedge_cancels = plan_open_hedge_cancels
    if live_entry_ref is not None:
        _PORTS.live_entry_ref = live_entry_ref
    if trace_position_cancel_assessment is not None:
        _PORTS.trace_position_cancel_assessment = trace_position_cancel_assessment
    _PORTS.extras.update(extras)


__all__ = [
    "ExecutionRuntimePorts",
    "execution_runtime_ports",
    "install_execution_runtime_ports",
]