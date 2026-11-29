"""IN_SAMPLE freeze candidate — generic market-cycle state detector (no hardcoded dates/prices)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from research_charts.market_cycle_forensic_v1 import infer_state


def load_default_config() -> dict[str, Any]:
    return {
        "version": "freeze_candidate_v1",
        "rebuild_window_bars": 12,
        "rebuild_weak_threshold": 0.35,
        "gap_thinning_min_width": 0.00035,
        "bottom_gap_min": 0.00025,
        "in_sample_contamination": True,
    }


class MarketCycleDetector:
    """Deterministic state from precomputed landscape features (causal inputs only)."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or load_default_config()

    def step(self, ctx: dict[str, Any], lower_union_delta: float = 0.0, price_bottom_sig: bool = False) -> str:
        rebuild = float(ctx.get("rebuild_rate_1h") or 0)
        return infer_state(ctx, rebuild, lower_union_delta, price_bottom_sig)

    @staticmethod
    def from_config_path(path: Path) -> "MarketCycleDetector":
        return MarketCycleDetector(json.loads(path.read_text(encoding="utf-8")))
