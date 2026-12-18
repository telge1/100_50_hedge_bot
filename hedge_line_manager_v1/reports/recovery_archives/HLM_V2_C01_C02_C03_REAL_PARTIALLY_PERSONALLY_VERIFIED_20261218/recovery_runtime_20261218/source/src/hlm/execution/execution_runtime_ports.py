"""Injectable execution hooks (trace, hedge-cancel helpers, exchange error sanitize)."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable

EXECUTION_PORT_MISSING_PLAN_OPEN_HEDGE = "execution_runtime_port_missing:plan_open_hedge_cancels"
EXECUTION_PORT_MISSING_LIVE_ENTRY_REF = "execution_runtime_port_missing:live_entry_ref"
EXECUTION_PORT_MISSING_SANITIZE_EXCHANGE_ERROR = "execution_runtime_port_missing:sanitize_exchange_error"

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


def execution_runtime_ports_ready() -> bool:
    p = _PORTS
    return (
        p.plan_open_hedge_cancels is not None
        and p.live_entry_ref is not None
        and p.sanitize_exchange_error is not None
    )


def _require_extra(name: str) -> Any:
    fn = _PORTS.extras.get(name)
    if fn is None:
        raise RuntimeError(f"execution_runtime_port_missing:{name}")
    return fn


def round_trade_price(symbol: str, price: Decimal) -> Decimal:
    fn = _require_extra("round_trade_price")
    return fn(symbol.upper(), price)


def qty_step(symbol: str) -> Decimal:
    fn = _require_extra("qty_step")
    return fn(symbol.upper())


def current_start_timing() -> Any | None:
    fn = _PORTS.extras.get("current_start_timing")
    return fn() if callable(fn) else None


def current_entry_amend_timing() -> Any | None:
    fn = _PORTS.extras.get("current_entry_amend_timing")
    return fn() if callable(fn) else None


def trace_order_confirmation_result(**kwargs: Any) -> None:
    fn = _PORTS.extras.get("trace_order_confirmation_result")
    if not callable(fn):
        return
    try:
        fn(**kwargs)
    except Exception:
        pass


def get_long_exit_evidence(**kwargs: Any) -> Any:
    return _require_extra("get_long_exit_evidence")(**kwargs)


def ingest_rest_execution_rows(**kwargs: Any) -> Any:
    return _require_extra("ingest_rest_execution_rows")(**kwargs)


__all__ = [
    "EXECUTION_PORT_MISSING_LIVE_ENTRY_REF",
    "EXECUTION_PORT_MISSING_PLAN_OPEN_HEDGE",
    "EXECUTION_PORT_MISSING_SANITIZE_EXCHANGE_ERROR",
    "ExecutionRuntimePorts",
    "execution_runtime_ports",
    "execution_runtime_ports_ready",
    "install_execution_runtime_ports",
    "current_entry_amend_timing",
    "current_start_timing",
    "get_long_exit_evidence",
    "ingest_rest_execution_rows",
    "qty_step",
    "round_trade_price",
    "trace_order_confirmation_result",
]