"""Canonical parse of HlmLiveRealExecutor.reconcile_positions payloads (legacy import path)."""

from __future__ import annotations

from typing import Any

from hlm.positions.reconcile_normalize import normalize_reconcile_positions_bundle as _normalize_v2


def normalize_reconcile_positions_bundle(
    rec: dict[str, Any] | list[Any] | None,
    *,
    symbol: str,
) -> dict[str, Any]:
    result = _normalize_v2(rec, symbol=symbol)
    try:
        from .hlm_execution_trace_v1 import trace_positions_normalize_step

        trace_positions_normalize_step(symbol=symbol.strip().upper(), raw_bundle=rec, normalized=result)
    except Exception:
        pass
    return result


__all__ = ["normalize_reconcile_positions_bundle"]