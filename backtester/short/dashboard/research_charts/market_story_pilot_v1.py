"""Phase 6XS — causal market story pilot (Sep 15–19 2026)."""

from __future__ import annotations

import gzip
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

from research_charts.dynamic_liquidity_landscape_v1 import ema_regime
from research_charts.landscape_results_audit_v1 import iter_jsonl_gz
from research_charts.historical_lmv2_frozen_short_signal_v1 import _iso_z, _utc, parse_decision_close
from research_charts.liquidity_context_engine_v1 import candle_touches_pool

PILOT_VERSION = "market_story_pilot_v1"
WINDOW_START = "2026-09-15T00:00:00Z"
WINDOW_END_EXCLUSIVE = "2026-09-20T00:00:00Z"
WARMUP_START = "2026-04-01T00:00:00Z"
PD_PRIMARY = 10


def pilot_grid() -> list[datetime]:
    from research_charts.historical_lmv2_frozen_short_signal_v1 import decision_close_grid

    end = parse_decision_close(WINDOW_END_EXCLUSIVE) - timedelta(minutes=15)
    return decision_close_grid(parse_decision_close(WINDOW_START), end)


def member_row(m: dict, dc: str) -> dict:
    return {
        "pool_id": m["pool_id"],
        "side": m.get("side"),
        "bottom": float(m["lower_bound"]),
        "top": float(m["upper_bound"]),
        "strength": m.get("strength"),
        "strength_class": m.get("strength_class"),
        "known_at": m.get("known_at") or m.get("first_known_at"),
        "decision_close": dc,
    }


def diff_pools(prev: dict[str, dict], cur: dict[str, dict]) -> dict[str, list[str]]:
    p, c = set(prev), set(cur)
    return {
        "new_active": sorted(c - p),
        "lost_active": sorted(p - c),
        "retained": sorted(p & c),
    }


def densest_cluster(side: dict) -> dict | None:
    clusters = side.get("clusters") or []
    if not clusters:
        return None
    return max(clusters, key=lambda x: (x.get("pool_count", 0), x.get("width", 0), x.get("max_overlap_depth", 0)))


def touches_in_bar(bar: dict, pools: dict[str, dict]) -> list[str]:
    lo, hi = float(bar["low"]), float(bar["high"])
    hit = []
    for pid, p in pools.items():
        if candle_touches_pool(lo, hi, p["bottom"], p["top"]):
            hit.append(pid)
    return hit


def segment_phases(bars15: list[dict], grid: list[datetime]) -> list[dict]:
    """Price/EMA rule-based phases (documented; not outcome-tuned)."""
    phases = []
    i = 0
    closed = { _utc(b["close_time"]): b for b in bars15 }
    while i < len(grid):
        dc = grid[i]
        b = closed.get(dc)
        if not b:
            i += 1
            continue
        reg = ema_regime(bars15, dc)
        if not reg.get("ready"):
            i += 1
            continue
        # consolidation: next 8 bars range
        chunk = [closed.get(grid[j]) for j in range(i, min(i + 8, len(grid)))]
        chunk = [c for c in chunk if c]
        if len(chunk) >= 6:
            rng = max(float(x["high"]) for x in chunk) - min(float(x["low"]) for x in chunk)
            mid = float(chunk[0]["close"])
            if rng / mid < 0.012:
                label = "consolidation"
                j = i + 8
            elif reg["regime"] in ("bearish", "mixed_below_200") and float(b["close"]) < reg["ema20"]:
                label = "downtrend"
                j = i + 4
            elif reg["regime"] in ("bullish", "mixed_above_200") and float(b["close"]) > reg["ema20"]:
                label = "uptrend"
                j = i + 4
            else:
                label = "transition"
                j = i + 2
        else:
            label = "transition"
            j = i + 1
        phases.append(
            {
                "phase_start": _iso_z(dc),
                "phase_end": _iso_z(grid[min(j - 1, len(grid) - 1)]),
                "label": label,
                "price_start": float(b["close"]),
                "price_end": float(closed[grid[min(j - 1, len(grid) - 1)]]["close"]) if grid[min(j - 1, len(grid) - 1)] in closed else None,
                "regime": reg.get("regime"),
            }
        )
        i = j
    return phases


def load_6x_snapshots(in_root: Path, day: str, pd: int) -> dict[str, dict]:
    p = in_root / "full_landscape_snapshots" / f"{day}.jsonl.gz"
    out = {}
    if not p.exists():
        return out
    for row in iter_jsonl_gz(p):
        if row.get("pd") == pd:
            out[row["decision_close"]] = row
    return out


def parity_check(ch_snap: dict, x_snap: dict | None) -> dict:
    if not x_snap:
        return {"parity": "NO_6X_ROW"}
    return {
        "parity": "OK" if ch_snap["price"] == x_snap.get("price") else "PRICE_MISMATCH",
        "ch_upper_clusters": len(ch_snap["upper"]["clusters"]),
        "x6_upper_clusters": len(x_snap["upper"]["clusters"]),
    }
