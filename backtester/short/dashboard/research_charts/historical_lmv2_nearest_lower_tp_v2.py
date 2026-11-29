"""Nearest-lower TP gate V2 — does not modify frozen find_short_entry_15m_v1."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

STRATEGY_VARIANT = "FLOOR_GUARD_SHORT_NEAREST_LOWER_V2"
REJECT_MIN_TP_NEAREST_LOWER = "REJECT_MIN_TP_NEAREST_LOWER"
NO_VALID_LOWER = "NO_VALID_LOWER"


def gap_pct_signal_close_to_lower_top(signal_close: float, lower_top: float) -> float:
    return (signal_close - lower_top) / signal_close * 100.0


def nearest_eligible_lower_pool(
    pools: list[dict],
    signal_close: float,
    moment: datetime,
) -> dict | None:
    """Same eligibility as frozen ``next_lower`` choices, without MIN_TP scan."""
    choices = [
        pool
        for pool in pools
        if pool["side"] == "lower"
        and pool["known"] <= moment
        and pool["top"] < signal_close
        and (pool["break_at"] is None or pool["break_at"] > moment)
    ]
    if not choices:
        return None
    choices.sort(key=lambda pool: (-pool["top"], pool["known"]))
    return choices[0]


@dataclass(frozen=True)
class NearestLowerTpDecision:
    nearest: dict | None
    gap_pct: float | None
    allowed: bool
    block_reason: str | None


def evaluate_nearest_lower_tp_gate(
    pools: list[dict],
    signal_close: float,
    moment: datetime,
    min_tp_pct: float,
) -> NearestLowerTpDecision:
    nearest = nearest_eligible_lower_pool(pools, signal_close, moment)
    if nearest is None:
        return NearestLowerTpDecision(None, None, False, NO_VALID_LOWER)
    gap = gap_pct_signal_close_to_lower_top(signal_close, float(nearest["top"]))
    if gap < min_tp_pct:
        return NearestLowerTpDecision(nearest, gap, False, REJECT_MIN_TP_NEAREST_LOWER)
    return NearestLowerTpDecision(nearest, gap, True, None)


def entry_setup_nearest_lower_v2(
    pools: list[dict],
    bar: dict,
    moment: datetime,
    fe: Any,
) -> tuple[tuple[dict, dict, dict, float] | None, str | None, dict[str, Any]]:
    """
    Upper/attach/bridge logic from frozen ``entry_setup``; TP from nearest lower + gate.

    Returns (setup, block_reason, trace_extra).
    """
    touched = [
        pool
        for pool in fe.open_pools(pools, "upper", moment, min_bottom=bar["close"])
        if bar["close"] > bar["open"] and fe.attached(pool, bar)
    ]
    trace: dict[str, Any] = {"upper_phase": False}
    if not touched:
        return None, "NO_ENTRY_SETUP", trace
    trace["upper_phase"] = True
    pool = min(touched, key=lambda item: (item["bottom"], item["known"]))
    upper = fe.next_upper(pools, pool, moment)
    gap = fe.gap_pct(pool, upper)
    if upper is None or gap is None or gap < fe.MIN_GAP_PCT:
        return None, "NO_ENTRY_SETUP", trace

    signal_close = float(bar["close"])
    gate = evaluate_nearest_lower_tp_gate(pools, signal_close, moment, float(fe.MIN_TP_PCT))
    trace.update(
        {
            "nearest_lower_pool_id": gate.nearest["pool_id"] if gate.nearest else None,
            "nearest_lower_top": float(gate.nearest["top"]) if gate.nearest else None,
            "nearest_lower_gap_pct": gate.gap_pct,
            "min_tp_pct": float(fe.MIN_TP_PCT),
        }
    )
    if gate.block_reason == NO_VALID_LOWER:
        return None, NO_VALID_LOWER, trace
    if gate.block_reason == REJECT_MIN_TP_NEAREST_LOWER:
        return None, REJECT_MIN_TP_NEAREST_LOWER, trace
    assert gate.nearest is not None
    return (pool, upper, gate.nearest, gap), None, trace
