"""Probe long/short qty from reconcile_positions payloads (dict or list shapes)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle


def probe_quantities_from_reconcile(
    rec: dict[str, Any] | None,
    *,
    symbol: str,
) -> dict[str, Any]:
    """
    Unified probe for worker/autonomous paths.

    Returns normalized quantities when ``rec.ok``; otherwise ok=False without implying flat.
    """
    norm = normalize_reconcile_positions_bundle(rec, symbol=symbol)
    if not norm.get("ok"):
        return {
            "ok": False,
            "long_qty": None,
            "short_qty": None,
            "reason": norm.get("reason"),
            "positions_shape": type((rec or {}).get("positions")).__name__ if rec else "none",
        }
    return {
        "ok": True,
        "long_qty": norm.get("long_qty"),
        "short_qty": norm.get("short_qty"),
        "reason": None,
        "positions_shape": type((rec or {}).get("positions")).__name__ if rec else "none",
    }


def probe_long_qty_from_reconcile(rec: dict[str, Any] | None, *, symbol: str) -> Decimal:
    probe = probe_quantities_from_reconcile(rec, symbol=symbol)
    if not probe.get("ok"):
        return Decimal("0")
    return Decimal(str(probe.get("long_qty") or "0"))