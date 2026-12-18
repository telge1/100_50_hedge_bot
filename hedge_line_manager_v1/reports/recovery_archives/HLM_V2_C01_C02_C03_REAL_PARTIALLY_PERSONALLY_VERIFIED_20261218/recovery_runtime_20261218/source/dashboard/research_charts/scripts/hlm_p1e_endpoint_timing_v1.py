#!/usr/bin/env python3
"""Compare LIGHT vs FULL finalize timing (mock readiness, no network)."""

from __future__ import annotations

import os
import sys
import time
from decimal import Decimal
from pathlib import Path

_DASH = Path(__file__).resolve().parents[2]
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

os.environ["HLM_LIVE_READINESS_MOCK"] = "1"

from research_charts.hlm_live_finalize_v1 import FINALIZE_FULL, FINALIZE_LIGHT, finalize_preview_from_session  # noqa: E402
from research_charts.hlm_live_readiness_v1 import build_readiness  # noqa: E402


def _preview() -> dict:
    return {
        "symbol": "DOGEUSDT",
        "status": "PREVIEW",
        "execution_locked": True,
        "live_armed": False,
        "revision": 1,
        "strategy": {"planned_long_qty": "150"},
        "action_lines": [
            {
                "hedge_action": "hedge_open_50",
                "sim_drawing_id": "d1",
                "live_line_ref": "L1",
                "trigger_price_exchange": "0.05",
                "trigger_direction": "down",
            }
        ],
        "readiness": build_readiness(symbol="DOGEUSDT", planned_long_qty=Decimal("150")),
    }


def bench(mode: str, n: int = 200) -> float:
    t0 = time.perf_counter()
    for _ in range(n):
        p = _preview()
        if mode == "light":
            finalize_preview_from_session(None, p, {}, FINALIZE_LIGHT)
        else:
            finalize_preview_from_session(None, p, {}, FINALIZE_FULL)
    return (time.perf_counter() - t0) * 1000.0 / n


if __name__ == "__main__":
    light_ms = bench("light")
    full_ms = bench("full")
    print(
        {
            "finalize_light_avg_ms": round(light_ms, 3),
            "finalize_full_avg_ms": round(full_ms, 3),
            "mock_readiness": True,
            "iterations": 200,
        }
    )