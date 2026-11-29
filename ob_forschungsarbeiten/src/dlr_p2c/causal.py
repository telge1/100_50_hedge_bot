"""Causal return definitions for an event formed on [T0, T1).

The book change from B0 to B1 is known at T1, the first second whose start
includes every archived event with cts < T1. T1 is the earliest archive time,
not a measured live arrival time. Returns before T1 are concurrent, not future.
"""

from __future__ import annotations

import numpy as np

TICK = 0.00001
HORIZONS = (5, 10, 30, 60, 300, 900)
DELAYS = (0, 1, 2, 5, 10)
PRE_WINDOWS = (1, 5, 10, 30, 60, 300)
EXPECTED = {
    "bid_decrease": "down",
    "ask_decrease": "up",
    "bid_increase": "up",
    "ask_increase": "down",
}
# Fixed before any future return is scored.
CONTEXT_LOOKBACK_S = 10
CONTEXT_FLAT_TICKS = 2
CRASH_START = 14 * 3600 + 15 * 60
CRASH_END = 15 * 3600 + 15 * 60


def direction(value: float | None) -> str:
    if value is None or not np.isfinite(value):
        return "invalid"
    if value > 0:
        return "up"
    if value < 0:
        return "down"
    return "flat"


def pct_change(later: float | None, earlier: float | None) -> float | None:
    if later is None or earlier is None:
        return None
    if not np.isfinite(later) or not np.isfinite(earlier) or earlier <= 0 or later <= 0:
        return None
    return (later / earlier - 1.0) * 100.0


def at(mid: np.ndarray, idx: int) -> float | None:
    if idx < 0 or idx >= mid.size:
        return None
    value = float(mid[idx])
    if not np.isfinite(value):
        return None
    return value


def concurrent_return(mid: np.ndarray, t0: int) -> float | None:
    return pct_change(at(mid, t0 + 1), at(mid, t0))


def future_return(mid: np.ndarray, t1: int, horizon: int, delay: int = 0) -> float | None:
    decision = t1 + delay
    return pct_change(at(mid, decision + horizon), at(mid, decision))


def original_p2b_return(mid: np.ndarray, t0: int, horizon: int) -> float | None:
    """The P2B post-return: base is the mid at T0, end is T0+horizon.

    This includes the price move during event formation.
    """
    return pct_change(at(mid, t0 + horizon), at(mid, t0))


def prior_return(mid: np.ndarray, end_idx: int, lookback: int) -> float | None:
    return pct_change(at(mid, end_idx), at(mid, end_idx - lookback))


def price_context(mid: np.ndarray, t0: int) -> str:
    before = at(mid, t0 - CONTEXT_LOOKBACK_S)
    now = at(mid, t0)
    if before is None or now is None:
        return "UNKNOWN"
    delta_ticks = (now - before) / TICK
    if abs(delta_ticks) <= CONTEXT_FLAT_TICKS:
        return "FLAT_PRICE_CONTEXT"
    if delta_ticks > 0:
        return "UPWARD_PRICE_CONTEXT"
    return "DOWNWARD_PRICE_CONTEXT"


def concurrent_ticks(mid: np.ndarray, t0: int) -> float | None:
    p0 = at(mid, t0)
    p1 = at(mid, t0 + 1)
    if p0 is None or p1 is None:
        return None
    return abs(p1 - p0) / TICK


def stable_group(ticks: float | None) -> str | None:
    if ticks is None:
        return None
    if ticks <= 1e-6:
        return "unchanged"
    if ticks <= 1 + 1e-6:
        return "at_most_1_tick"
    if ticks <= 2 + 1e-6:
        return "at_most_2_ticks"
    return None


def summarize(values: list[float | None], expected: str | None) -> dict:
    dirs = [direction(v) for v in values]
    finite = [v for v in values if v is not None and np.isfinite(v)]
    up = dirs.count("up")
    down = dirs.count("down")
    flat = dirs.count("flat")
    invalid = dirs.count("invalid")
    scored = up + down + flat
    hits = None
    if expected in ("up", "down"):
        hits = sum(1 for item in dirs if item == expected)
    arr = np.array(finite, dtype=float) if finite else np.array([], dtype=float)
    return {
        "n_input": len(values),
        "n_up": up,
        "n_down": down,
        "n_flat": flat,
        "n_invalid": invalid,
        "n_scored": scored,
        "n_hits": hits,
        "hit_rate": None if hits is None or scored == 0 else hits / scored,
        "median_return_pct": None if arr.size == 0 else float(np.median(arr)),
        "mean_return_pct": None if arr.size == 0 else float(np.mean(arr)),
        "p25_return_pct": None if arr.size == 0 else float(np.quantile(arr, 0.25)),
        "p75_return_pct": None if arr.size == 0 else float(np.quantile(arr, 0.75)),
        "std_return_pct": None if arr.size < 2 else float(np.std(arr, ddof=1)),
        "max_up_pct": None if arr.size == 0 else float(np.max(arr)),
        "max_down_pct": None if arr.size == 0 else float(np.min(arr)),
        "expected_direction": expected,
        "flat_is_not_a_hit": True,
        "invalid_is_not_zero": True,
    }


def forward_first_eligible(times: list[int], gap: int) -> list[bool]:
    """Keep the earliest event, then the next one at least `gap` seconds later.

    `times` must already be in the order the events become known. This does
    not look at returns and does not pick the largest event in a future cluster.
    """
    kept_flags = []
    last = None
    for ts in times:
        ok = last is None or ts - last >= gap
        kept_flags.append(ok)
        if ok:
            last = ts
    return kept_flags


def horizon_reaches_crash(t1: int, horizon: int) -> bool:
    end = t1 + horizon
    return not (end <= CRASH_START or t1 >= CRASH_END)


def event_inside_crash(t0: int) -> bool:
    return CRASH_START <= t0 < CRASH_END
