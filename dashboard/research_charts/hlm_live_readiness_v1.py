"""LIVE preview readiness — mockable read-only exchange snapshot."""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any


def _mock_mode() -> bool:
    return os.environ.get("HLM_LIVE_READINESS_MOCK", "").strip() != "0"


def build_readiness(
    *,
    symbol: str,
    planned_long_qty: Decimal,
    variant: str | None = None,
) -> dict[str, Any]:
    """variant A = no long position; B = existing long (requires explicit user flag later)."""
    sym = symbol.upper()
    if _mock_mode():
        v = (variant or "A").upper()
        return {
            "data_source": "MOCK",
            "exchange_verification": "MOCK_READINESS",
            "variant": v,
            "symbol": sym,
            "hedge_mode_ok": True,
            "position_idx_ok": True,
            "long_size": "0" if v == "A" else str(planned_long_qty),
            "short_size": "0",
            "open_orders_count": 0,
            "conditional_orders_count": 0,
            "margin_ok": None,
            "instrument_ok": True,
            "conflicts": [],
            "notes": ["P2 mock readiness — not production account state"],
        }
    return {
        "data_source": "UNAVAILABLE",
        "exchange_verification": "READINESS_NOT_LOADED",
        "symbol": sym,
        "notes": ["Set HLM_LIVE_READINESS_MOCK=0 and wire readonly adapter in P3+"],
    }