"""Fail-closed execution runtime port checks."""

from __future__ import annotations

from .execution_runtime_ports import (
    EXECUTION_PORT_MISSING_LIVE_ENTRY_REF,
    EXECUTION_PORT_MISSING_PLAN_OPEN_HEDGE,
    execution_runtime_ports,
)


class ExecutionRuntimePortMissingError(RuntimeError):
    """Required execution hook is not wired."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def require_hedge_position_confirm_ports() -> None:
    ports = execution_runtime_ports()
    if ports.plan_open_hedge_cancels is None:
        raise ExecutionRuntimePortMissingError(EXECUTION_PORT_MISSING_PLAN_OPEN_HEDGE)
    if ports.live_entry_ref is None:
        raise ExecutionRuntimePortMissingError(EXECUTION_PORT_MISSING_LIVE_ENTRY_REF)


__all__ = [
    "ExecutionRuntimePortMissingError",
    "require_hedge_position_confirm_ports",
]