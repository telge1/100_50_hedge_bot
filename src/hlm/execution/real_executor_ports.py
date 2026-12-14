"""Typed accessors for real-executor runtime hooks (wired from dashboard shim)."""

from __future__ import annotations

from typing import Any, Callable

from .execution_port_guard import ExecutionRuntimePortMissingError
from .execution_runtime_ports import execution_runtime_ports

LoadCanonicalOrderManager = Callable[..., Any]
AuditOrderManagerCapabilities = Callable[[Any], dict[str, Any]]
WrapOrderManagerForTrace = Callable[[Any], Any]


def optional_extra(name: str) -> Any | None:
    return execution_runtime_ports().extras.get(name)


def _extra(name: str) -> Any:
    val = execution_runtime_ports().extras.get(name)
    if val is None:
        raise ExecutionRuntimePortMissingError(f"execution_runtime_port_missing:{name}")
    return val


def load_canonical_order_manager(*, require_credentials: bool = True) -> Any:
    return _extra("load_canonical_order_manager")(require_credentials=require_credentials)


def audit_order_manager_capabilities(om: Any) -> dict[str, Any]:
    return _extra("audit_order_manager_capabilities")(om)


def maybe_wrap_order_manager_for_trace(om: Any) -> Any:
    wrap = execution_runtime_ports().extras.get("maybe_wrap_order_manager_for_trace")
    if wrap is None:
        return om
    return wrap(om)


__all__ = [
    "_extra",
    "audit_order_manager_capabilities",
    "load_canonical_order_manager",
    "maybe_wrap_order_manager_for_trace",
    "optional_extra",
]