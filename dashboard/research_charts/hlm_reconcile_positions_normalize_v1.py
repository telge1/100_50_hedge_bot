"""Canonical parse of HlmLiveRealExecutor.reconcile_positions payloads (legacy import path)."""

from __future__ import annotations

from typing import Any

from hlm.positions.reconcile_normalize import normalize_reconcile_positions_bundle as _normalize_v2

from .hlm_reconciliation_runtime_shim_v1 import _wire_reconcile_normalize_trace_port

_wire_reconcile_normalize_trace_port()


def normalize_reconcile_positions_bundle(
    rec: dict[str, Any] | list[Any] | None,
    *,
    symbol: str,
) -> dict[str, Any]:
    return _normalize_v2(rec, symbol=symbol)


__all__ = ["normalize_reconcile_positions_bundle"]