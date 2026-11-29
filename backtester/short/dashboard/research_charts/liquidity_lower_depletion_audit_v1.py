"""Lower-pool ID transitions, local coverage, and gap geometry (research only)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from research_charts.liquidity_context_engine_v1 import (
    candle_touches_pool,
    merge_interval_clusters,
)

AUDIT_VERSION = "liquidity_lower_depletion_audit_v1"


def intersects_band(bottom: float, top: float, band_lo: float, band_hi: float) -> bool:
    return bottom <= band_hi and top >= band_lo


def clip_interval(bottom: float, top: float, band_lo: float, band_hi: float) -> tuple[float, float] | None:
    lo = max(bottom, band_lo)
    hi = min(top, band_hi)
    if hi < lo:
        return None
    return lo, hi


def union_intervals(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not intervals:
        return []
    ints = sorted(intervals, key=lambda x: x[0])
    out = [ints[0]]
    for lo, hi in ints[1:]:
        pl, ph = out[-1]
        if lo <= ph + 1e-12:
            out[-1] = (pl, max(ph, hi))
        else:
            out.append((lo, hi))
    return out


def union_length(intervals: list[tuple[float, float]]) -> float:
    return sum(hi - lo for lo, hi in union_intervals(intervals))


def coverage_in_band(
    lowers: list[dict],
    band_lo: float,
    band_hi: float,
) -> dict[str, Any]:
    clips: list[tuple[float, float]] = []
    raw_width = 0.0
    ids: list[str] = []
    strong = 0
    for p in lowers:
        b, t = float(p["bottom"]), float(p["top"])
        if not intersects_band(b, t, band_lo, band_hi):
            continue
        c = clip_interval(b, t, band_lo, band_hi)
        if c:
            clips.append(c)
            raw_width += c[1] - c[0]
            ids.append(str(p["pool_id"]))
            if p.get("strength_class") in ("Strong", "Very Strong"):
                strong += 1
    merged = union_intervals(clips)
    band_w = band_hi - band_lo
    in_band_pools = [p for p in lowers if intersects_band(float(p["bottom"]), float(p["top"]), band_lo, band_hi)]
    geom_clusters = merge_interval_clusters(
        [{"pool_id": p["pool_id"], "bottom": p["bottom"], "top": p["top"]} for p in in_band_pools],
        dedupe_micro_normal=True,
    )
    return {
        "active_lower_ids": ids,
        "active_lower_count": len(ids),
        "raw_sum_interval_width": raw_width,
        "union_coverage_width": union_length(merged),
        "union_coverage_pct_of_band": union_length(merged) / band_w * 100.0 if band_w else 0.0,
        "independent_cluster_count": len(geom_clusters),
        "strong_very_count": strong,
        "merged_intervals": [{"bottom": lo, "top": hi} for lo, hi in merged],
        "geom_cluster_count": len(geom_clusters),
    }


def diff_active_sets(
    before: dict[str, dict],
    after: dict[str, dict],
) -> dict[str, list[str]]:
    b_ids = set(before)
    a_ids = set(after)
    return {
        "retained": sorted(b_ids & a_ids),
        "removed": sorted(b_ids - a_ids),
        "added": sorted(a_ids - b_ids),
    }


def bounds_strength_changes(
    before: dict[str, dict],
    after: dict[str, dict],
    retained: list[str],
) -> list[dict]:
    out = []
    for pid in retained:
        b, a = before[pid], after[pid]
        if (b["bottom"], b["top"]) != (a["bottom"], a["top"]):
            out.append({"pool_id": pid, "change": "bounds", "from": [b["bottom"], b["top"]], "to": [a["bottom"], a["top"]]})
        if b.get("strength") != a.get("strength") or b.get("strength_class") != a.get("strength_class"):
            out.append(
                {
                    "pool_id": pid,
                    "change": "strength",
                    "from": [b.get("strength"), b.get("strength_class")],
                    "to": [a.get("strength"), a.get("strength_class")],
                }
            )
    return out


def new_uncovered_gaps(
    prev_merged: list[dict],
    next_merged: list[dict],
    band_lo: float,
    band_hi: float,
) -> list[dict]:
    """Intervals in band covered at prev but not at next (geometric only)."""
    prev_u = union_intervals([(float(x["bottom"]), float(x["top"])) for x in prev_merged])
    next_u = union_intervals([(float(x["bottom"]), float(x["top"])) for x in next_merged])
    gaps: list[dict] = []
    # scan band in fine steps via subtracting next from prev coverage
    def covered(price: float, unions: list[tuple[float, float]]) -> bool:
        return any(lo <= price <= hi for lo, hi in unions)

    # compare union segments: prev - next
    for lo, hi in prev_u:
        lo = max(lo, band_lo)
        hi = min(hi, band_hi)
        if hi < lo:
            continue
        # find subsegments not in next_u
        cursor = lo
        while cursor <= hi:
            if covered(cursor, next_u):
                cursor += 1e-6
                continue
            gap_lo = cursor
            while cursor <= hi and not covered(cursor, next_u):
                cursor += 1e-6
            gaps.append({"bottom": gap_lo, "top": min(cursor, hi), "width": min(cursor, hi) - gap_lo})
    return [g for g in gaps if g["width"] > 1e-8]


def touch_pool_1m(
    m1: dict[datetime, dict],
    bottom: float,
    top: float,
    start: datetime,
    end: datetime,
) -> list[dict]:
    touches = []
    for k in sorted(m1):
        if k < start or k > end:
            continue
        bar = m1[k]
        if candle_touches_pool(bar["low"], bar["high"], bottom, top):
            touches.append({"time": k, "low": bar["low"], "high": bar["high"]})
    return touches


def classify_touch_inactive(
    *,
    touched: bool,
    left_at: str | None,
    still_active_later: bool,
) -> str:
    if left_at and touched:
        return "TOUCHED_THEN_LEFT_ACTIVE"
    if touched and not left_at:
        return "TOUCHED_STILL_ACTIVE"
    if left_at and not touched:
        return "LEFT_ACTIVE_WITHOUT_OBSERVED_TOUCH"
    return "UNKNOWN_CAUSAL_ORDER"


def deterministic_hash(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()
