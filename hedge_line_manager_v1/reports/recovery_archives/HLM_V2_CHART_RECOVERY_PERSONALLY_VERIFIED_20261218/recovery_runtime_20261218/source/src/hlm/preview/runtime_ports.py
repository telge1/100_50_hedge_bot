"""Injectable trace hooks for preview read-model merges (dashboard wiring)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

TraceChartLineCanonical = Callable[..., None]


@dataclass
class PreviewRuntimePorts:
    trace_chart_line_canonical: TraceChartLineCanonical | None = None
    extras: dict[str, Any] = field(default_factory=dict)


_PORTS = PreviewRuntimePorts()


def preview_runtime_ports() -> PreviewRuntimePorts:
    return _PORTS


def install_preview_runtime_ports(
    *,
    trace_chart_line_canonical: TraceChartLineCanonical | None = None,
    **extras: Any,
) -> None:
    global _PORTS
    if trace_chart_line_canonical is not None:
        _PORTS.trace_chart_line_canonical = trace_chart_line_canonical
    _PORTS.extras.update(extras)


def trace_chart_line_canonical(**kwargs: Any) -> None:
    fn = _PORTS.trace_chart_line_canonical
    if not callable(fn):
        return
    try:
        fn(**kwargs)
    except Exception:
        pass