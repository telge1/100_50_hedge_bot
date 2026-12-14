"""Canonical parse of HlmLiveRealExecutor.reconcile_positions payloads (legacy import path)."""

from __future__ import annotations

from typing import Any

from hlm.positions.reconcile_normalize import normalize_reconcile_positions_bundle as _normalize_v2


def normalize_reconcile_positions_bundle(
    rec: dict[str, Any] | list[Any] | None,
    *,
    symbol: str,
) -> dict[str, Any]:
    from hlm.positions.normalize_trace_port import install_reconcile_normalize_trace_port

    try:
        from .hlm_execution_trace_v1 import trace_positions_normalize_step

        install_reconcile_normalize_trace_port(trace_positions_normalize_step=trace_positions_normalize_step)
    except Exception:
        pass
    return _normalize_v2(rec, symbol=symbol)


__all__ = ["normalize_reconcile_positions_bundle"]