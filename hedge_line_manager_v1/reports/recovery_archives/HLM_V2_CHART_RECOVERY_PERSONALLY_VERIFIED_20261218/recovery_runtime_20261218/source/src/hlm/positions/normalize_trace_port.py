"""Optional execution-trace hook for reconcile positions normalization."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

TraceNormalizeHook = Callable[..., None]


@dataclass
class ReconcileNormalizeTracePort:
    trace_positions_normalize_step: TraceNormalizeHook | None = None
    extras: dict[str, Any] = field(default_factory=dict)


_PORT = ReconcileNormalizeTracePort()


def reconcile_normalize_trace_port() -> ReconcileNormalizeTracePort:
    return _PORT


def install_reconcile_normalize_trace_port(
    *,
    trace_positions_normalize_step: TraceNormalizeHook | None = None,
    **extras: Any,
) -> None:
    global _PORT
    if trace_positions_normalize_step is not None:
        _PORT.trace_positions_normalize_step = trace_positions_normalize_step
    if extras:
        _PORT.extras.update(extras)


def emit_reconcile_normalize_trace(
    *,
    symbol: str,
    raw_bundle: Any,
    normalized: dict[str, Any],
) -> None:
    hook = reconcile_normalize_trace_port().trace_positions_normalize_step
    if hook is None:
        return
    try:
        hook(symbol=symbol, raw_bundle=raw_bundle, normalized=normalized)
    except Exception:
        pass


__all__ = [
    "emit_reconcile_normalize_trace",
    "install_reconcile_normalize_trace_port",
    "reconcile_normalize_trace_port",
]