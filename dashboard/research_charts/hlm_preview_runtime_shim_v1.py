"""Wire preview runtime ports for dashboard legacy import paths."""

from __future__ import annotations

from hlm.preview.runtime_ports import install_preview_runtime_ports


def _wire_preview_runtime_ports() -> None:
    from .hlm_execution_trace_v1 import trace_chart_line_canonical

    install_preview_runtime_ports(trace_chart_line_canonical=trace_chart_line_canonical)


__all__ = ["_wire_preview_runtime_ports"]