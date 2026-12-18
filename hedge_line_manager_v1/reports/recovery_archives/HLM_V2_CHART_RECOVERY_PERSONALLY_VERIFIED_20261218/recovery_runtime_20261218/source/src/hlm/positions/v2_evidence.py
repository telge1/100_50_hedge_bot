"""Map V2 REST position reads to reconcile-shaped evidence (no I/O)."""

from __future__ import annotations

from typing import Any

from hlm.exchange.bybit.rest.models import PositionsReadResult


def reconcile_dict_from_positions_read(result: PositionsReadResult) -> dict[str, Any]:
    """Build legacy-compatible reconcile payload for central authority ingest."""
    base_read = {
        "ok": result.ok,
        "transport_status": result.transport_status or ("success" if result.ok else result.outcome.value),
        "data_validity": result.data_validity or ("valid" if result.ok else "unknown"),
    }
    if not result.ok:
        return {
            "ok": False,
            "reason": result.message or result.outcome.value,
            "positions": None,
            "positions_read": base_read,
        }
    rows = [leg.to_legacy_row() for leg in result.long_legs] + [
        leg.to_legacy_row() for leg in result.short_legs
    ]
    return {
        "ok": True,
        "positions": rows,
        "positions_read": base_read,
    }