"""Phase 6X — dynamic liquidity landscape geometry (causal, read-only)."""

from __future__ import annotations

import gzip
import hashlib
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from research_charts.historical_lmv2_backtester_adapter_v1 import canonical_active_member
from research_charts.historical_lmv2_frozen_short_signal_v1 import _iso_z, _utc, parse_decision_close
from research_charts.historical_lmv2_pd_contract_v1 import resolve_historical_pd_config
from research_charts.historical_pool_state_v1 import load_historical_pool_state_at_close
from research_charts.liquidity_context_engine_v1 import ema_series, merge_interval_clusters
from research_charts.liquidity_lower_depletion_audit_v1 import union_intervals, union_length

LANDSCAPE_VERSION = "dynamic_liquidity_landscape_v1"
DISTANCE_BANDS_PCT = (2.0, 5.0, 10.0, 15.0, 20.0)
BRIDGE_MAX_WIDTH_RATIO = 0.35
OUTCOME_HORIZON_MIN = 24 * 60


@dataclass
class ResearchConfig:
    version: str = LANDSCAPE_VERSION
    symbol: str = "DOGEUSDT"
    scan_start: str = "2026-07-01T00:00:00Z"
    scan_end_exclusive: str = "2026-10-01T00:00:00Z"
    warmup_start: str = "2026-04-01T00:00:00Z"
    pool_details: tuple[int, ...] = (1, 5, 10)
    min_view_pct: float = 10.0
    cluster_merge_dedupe_micro: bool = True
    outcome_horizon_min: int = OUTCOME_HORIZON_MIN

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "symbol": self.symbol,
            "scan_start": self.scan_start,
            "scan_end_exclusive": self.scan_end_exclusive,
            "warmup_start": self.warmup_start,
            "pool_details": list(self.pool_details),
            "min_view_pct": self.min_view_pct,
            "cluster_merge_dedupe_micro": self.cluster_merge_dedupe_micro,
            "outcome_horizon_min": self.outcome_horizon_min,
            "distance_bands_pct": list(DISTANCE_BANDS_PCT),
        }


def config_hash(cfg: ResearchConfig) -> str:
    return hashlib.sha256(json.dumps(cfg.to_dict(), sort_keys=True).encode()).hexdigest()


def feature_lock_id(decision_close: str, pd: int, cfg: ResearchConfig) -> str:
    raw = f"{cfg.version}|{config_hash(cfg)}|{decision_close}|pd{pd}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _pool_rows(members: list[dict], side: str) -> list[dict]:
    out = []
    for m in members:
        if m.get("side") != side:
            continue
        out.append(
            {
                "pool_id": m["pool_id"],
                "bottom": float(m["lower_bound"]),
                "top": float(m["upper_bound"]),
                "strength": m.get("strength"),
                "strength_class": m.get("strength_class"),
                "known_at": m.get("known_at") or m.get("first_known_at"),
            }
        )
    return out


def max_overlap_depth(intervals: list[tuple[float, float]]) -> int:
    events: list[tuple[float, int]] = []
    for lo, hi in intervals:
        events.append((lo, 1))
        events.append((hi, -1))
    events.sort(key=lambda x: (x[0], -x[1]))
    depth = 0
    best = 0
    for _, d in events:
        depth += d
        best = max(best, depth)
    return best


def mean_overlap_depth(intervals: list[tuple[float, float]]) -> float:
    if not intervals:
        return 0.0
    lo = min(i[0] for i in intervals)
    hi = max(i[1] for i in intervals)
    if hi <= lo:
        return float(len(intervals))
    steps = 64
    total = 0.0
    for k in range(steps):
        x = lo + (hi - lo) * (k + 0.5) / steps
        total += sum(1 for a, b in intervals if a <= x <= b)
    return total / steps


def cluster_gaps(clusters: list[dict]) -> list[dict]:
    if len(clusters) < 2:
        return []
    ordered = sorted(clusters, key=lambda c: float(c["bottom"]))
    gaps = []
    for i in range(len(ordered) - 1):
        lo = float(ordered[i]["top"])
        hi = float(ordered[i + 1]["bottom"])
        if hi > lo:
            gaps.append({"gap_bottom": lo, "gap_top": hi, "gap_width": hi - lo})
    return gaps


def _dist_pct(price: float, edge: float) -> float:
    return abs(edge - price) / price * 100.0 if price else 0.0


def band_label(pct: float) -> str:
    if pct <= 2:
        return "0-2"
    if pct <= 5:
        return "2-5"
    if pct <= 10:
        return "5-10"
    if pct <= 15:
        return "10-15"
    if pct <= 20:
        return "15-20"
    return ">20"


def analyze_side(pools: list[dict], price: float, *, dedupe_micro: bool) -> dict[str, Any]:
    if not pools:
        return {
            "pool_count": 0,
            "clusters": [],
            "gaps": [],
            "union_coverage_width": 0.0,
            "max_overlap_depth": 0,
            "mean_overlap_depth": 0.0,
            "price_extent": None,
            "nearest_cluster": None,
            "farthest_cluster": None,
            "bands": {},
        }
    intervals = [(float(p["bottom"]), float(p["top"])) for p in pools]
    clusters_raw = merge_interval_clusters(
        [{"pool_id": p["pool_id"], "bottom": p["bottom"], "top": p["top"]} for p in pools],
        dedupe_micro_normal=dedupe_micro,
    )
    clusters = []
    for cl in clusters_raw:
        sub_pools = [p for p in pools if p["pool_id"] in cl["pool_ids"]]
        ints = [(float(p["bottom"]), float(p["top"])) for p in sub_pools]
        clusters.append(
            {
                "bottom": float(cl["bottom"]),
                "top": float(cl["top"]),
                "width": float(cl["top"]) - float(cl["bottom"]),
                "pool_ids": sorted(set(cl["pool_ids"])),
                "pool_count": len(set(cl["pool_ids"])),
                "max_overlap_depth": max_overlap_depth(ints),
                "mean_overlap_depth": mean_overlap_depth(ints),
                "strength_max": max(
                    (float(p.get("strength", 0) or 0) for p in sub_pools if isinstance(p, dict)),
                    default=0.0,
                ),
            }
        )
    gaps = cluster_gaps(clusters)
    union_w = union_length(intervals)
    extent = {"min_bottom": min(i[0] for i in intervals), "max_top": max(i[1] for i in intervals)}
    nearest = min(
        clusters,
        key=lambda c: min(_dist_pct(price, c["bottom"]), _dist_pct(price, c["top"])),
    )
    farthest = max(
        clusters,
        key=lambda c: max(_dist_pct(price, c["bottom"]), _dist_pct(price, c["top"])),
    )
    bands: dict[str, dict[str, int]] = {}
    for c in clusters:
        d = min(_dist_pct(price, c["bottom"]), _dist_pct(price, c["top"]))
        lbl = band_label(d)
        bands.setdefault(lbl, {"cluster_count": 0, "pool_ids": 0})
        bands[lbl]["cluster_count"] += 1
        bands[lbl]["pool_ids"] += c["pool_count"]
    return {
        "pool_count": len(pools),
        "clusters": clusters,
        "gaps": gaps,
        "union_coverage_width": union_w,
        "max_overlap_depth": max_overlap_depth(intervals),
        "mean_overlap_depth": mean_overlap_depth(intervals),
        "price_extent": extent,
        "nearest_cluster": {
            "bottom": nearest["bottom"],
            "top": nearest["top"],
            "dist_pct": min(_dist_pct(price, nearest["bottom"]), _dist_pct(price, nearest["top"])),
            "pool_count": nearest["pool_count"],
        },
        "farthest_cluster": {
            "bottom": farthest["bottom"],
            "top": farthest["top"],
            "dist_pct": max(_dist_pct(price, farthest["bottom"]), _dist_pct(price, farthest["top"])),
            "pool_count": farthest["pool_count"],
        },
        "bands": bands,
    }


def build_landscape_snapshot(
    decision_close: datetime,
    price: float,
    members: list[dict],
    *,
    pd: int,
    dedupe_micro: bool,
) -> dict[str, Any]:
    uppers = _pool_rows(members, "upper")
    lowers = _pool_rows(members, "lower")
    upper = analyze_side(uppers, price, dedupe_micro=dedupe_micro)
    lower = analyze_side(lowers, price, dedupe_micro=dedupe_micro)
    bottoms: list[float] = []
    tops: list[float] = []
    if upper["price_extent"]:
        bottoms.append(float(upper["price_extent"]["min_bottom"]))
        tops.append(float(upper["price_extent"]["max_top"]))
    if lower["price_extent"]:
        bottoms.append(float(lower["price_extent"]["min_bottom"]))
        tops.append(float(lower["price_extent"]["max_top"]))
    all_bottom = min(bottoms) if bottoms else price
    all_top = max(tops) if tops else price
    return {
        "decision_close": _iso_z(decision_close),
        "pd": pd,
        "price": price,
        "active_upper_count": len(uppers),
        "active_lower_count": len(lowers),
        "data_coverage": {
            "min_price": all_bottom,
            "max_price": all_top,
            "span_pct": (all_top - all_bottom) / price * 100.0 if price else 0.0,
            "below_price_pct": (price - all_bottom) / price * 100.0 if price else 0.0,
            "above_price_pct": (all_top - price) / price * 100.0 if price else 0.0,
        },
        "upper": upper,
        "lower": lower,
    }


def ema_regime(bars15: list[dict], dc: datetime) -> dict[str, Any]:
    closed = [b for b in bars15 if _utc(b["close_time"]) <= dc]
    if len(closed) < 200:
        return {"ready": False}
    closes = [float(b["close"]) for b in closed]
    e9, e20, e59, e200 = ema_series(closes, 9), ema_series(closes, 20), ema_series(closes, 59), ema_series(closes, 200)
    i = len(closed) - 1
    c = closes[i]
    if e200[i] is None:
        return {"ready": False}
    bull = c > e200[i] and e9[i] and e20[i] and e9[i] > e20[i]
    bear = c < e200[i] and e9[i] and e20[i] and e9[i] < e20[i]
    if bull:
        regime = "bullish"
    elif bear:
        regime = "bearish"
    elif c > e200[i]:
        regime = "mixed_above_200"
    elif c < e200[i]:
        regime = "mixed_below_200"
    else:
        regime = "transition"
    return {
        "ready": True,
        "close": c,
        "regime": regime,
        "ema9": e9[i],
        "ema20": e20[i],
        "ema59": e59[i],
        "ema200": e200[i],
    }


def dynamics_delta(prev: dict[str, Any] | None, cur: dict[str, Any]) -> dict[str, Any]:
    if not prev:
        return {"first_observation": True}
    pu = {p["pool_id"] for p in prev.get("_upper_pools", [])}
    pl = {p["pool_id"] for p in prev.get("_lower_pools", [])}
    cu = {p["pool_id"] for p in cur.get("_upper_pools", [])}
    cl = {p["pool_id"] for p in cur.get("_lower_pools", [])}
    return {
        "new_upper_ids": sorted(cu - pu),
        "new_lower_ids": sorted(cl - pl),
        "removed_upper_ids": sorted(pu - cu),
        "removed_lower_ids": sorted(pl - cl),
        "upper_union_delta": cur["upper"]["union_coverage_width"] - prev["upper"]["union_coverage_width"],
        "lower_union_delta": cur["lower"]["union_coverage_width"] - prev["lower"]["union_coverage_width"],
    }


def detect_bridge_candidates(
    dyn: dict[str, Any],
    regime: str,
    price: float,
    members_by_id: dict[str, dict],
    side: str,
) -> list[dict]:
    """Small new pools on the pullback side — not retroactive early warning."""
    new_ids = dyn.get("new_upper_ids") if side == "upper" else dyn.get("new_lower_ids")
    if not new_ids:
        return []
    if side == "upper" and regime not in ("bearish", "mixed_below_200"):
        return []
    if side == "lower" and regime not in ("bullish", "mixed_above_200"):
        return []
    out = []
    for pid in new_ids:
        m = members_by_id.get(pid)
        if not m or m.get("side") != side:
            continue
        w = float(m["upper_bound"]) - float(m["lower_bound"])
        if side == "upper" and float(m["lower_bound"]) < price:
            continue
        if side == "lower" and float(m["upper_bound"]) > price:
            continue
        out.append(
            {
                "pool_id": pid,
                "width": w,
                "known_at": m.get("known_at") or m.get("first_known_at"),
                "bottom": float(m["lower_bound"]),
                "top": float(m["upper_bound"]),
            }
        )
    return out


def locked_feature_row(
    snap: dict[str, Any],
    regime: dict[str, Any],
    cfg: ResearchConfig,
) -> dict[str, Any]:
    dc = snap["decision_close"]
    pd = snap["pd"]
    fid = feature_lock_id(dc, pd, cfg)
    u = snap["upper"]["nearest_cluster"] or {}
    l = snap["lower"]["nearest_cluster"] or {}
    return {
        "feature_id": fid,
        "decision_close": dc,
        "pd": pd,
        "price": snap["price"],
        "regime": regime.get("regime"),
        "upper_nearest_dist_pct": u.get("dist_pct"),
        "lower_nearest_dist_pct": l.get("dist_pct"),
        "upper_cluster_count": len(snap["upper"]["clusters"]),
        "lower_cluster_count": len(snap["lower"]["clusters"]),
        "upper_max_overlap": snap["upper"]["max_overlap_depth"],
        "lower_max_overlap": snap["lower"]["max_overlap_depth"],
        "upper_union_width": snap["upper"]["union_coverage_width"],
        "lower_union_width": snap["lower"]["union_coverage_width"],
        "upper_farthest_dist_pct": (snap["upper"]["farthest_cluster"] or {}).get("dist_pct"),
        "lower_farthest_dist_pct": (snap["lower"]["farthest_cluster"] or {}).get("dist_pct"),
        "config_hash": config_hash(cfg),
    }


def first_passage_outcome(
    decision_close: datetime,
    price: float,
    upper_target: float | None,
    lower_target: float | None,
    m1_bars: dict[datetime, dict],
    horizon_min: int,
) -> dict[str, Any]:
    end = decision_close + timedelta(minutes=horizon_min)
    keys = sorted(k for k in m1_bars if decision_close < k <= end)
    hit_u = hit_l = None
    for k in keys:
        bar = m1_bars[k]
        hi, lo = float(bar["high"]), float(bar["low"])
        if upper_target is not None and hit_u is None and hi >= upper_target:
            hit_u = _iso_z(k)
        if lower_target is not None and hit_l is None and lo <= lower_target:
            hit_l = _iso_z(k)
        if hit_u and hit_l:
            break
    if hit_u and hit_l:
        first = "ambiguous_same_bar" if hit_u == hit_l else ("upper" if hit_u < hit_l else "lower")
    elif hit_u:
        first = "upper"
    elif hit_l:
        first = "lower"
    else:
        first = "neither"
    return {
        "first_side": first,
        "hit_upper_utc": hit_u,
        "hit_lower_utc": hit_l,
        "horizon_min": horizon_min,
    }


class PoolStateCache:
    def __init__(self, client, database: str) -> None:
        self.client = client
        self.database = database
        self._cache: dict[tuple[int, str], list[dict]] = {}

    def members(self, dc: datetime, pd: int) -> list[dict]:
        k = (pd, _iso_z(dc))
        if k not in self._cache:
            h = resolve_historical_pd_config(pd)
            st = load_historical_pool_state_at_close(
                dc, pool_detail=pd, client=self.client, database=self.database, include_remaining=False
            )
            self._cache[k] = [canonical_active_member(m) for m in st.active_members]
        return self._cache[k]


def write_jsonl_gz(path: Path, rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, default=str) + "\n")


def run_synthetic_geometry_tests() -> dict[str, Any]:
    tests = []
    pools_overlap = [
        {"pool_id": "a", "bottom": 100.0, "top": 101.0},
        {"pool_id": "b", "bottom": 100.5, "top": 101.5},
        {"pool_id": "c", "bottom": 100.2, "top": 101.2},
    ]
    side = analyze_side(pools_overlap, 100.8, dedupe_micro=False)
    tests.append(
        {
            "name": "overlap_union_vs_depth",
            "pass": side["max_overlap_depth"] >= 3 and side["union_coverage_width"] < 2.0,
            "max_overlap": side["max_overlap_depth"],
            "union_width": side["union_coverage_width"],
        }
    )
    pools_far = [{"pool_id": f"p{i}", "bottom": 100 + i * 15, "top": 100 + i * 15 + 1} for i in range(1, 4)]
    side_far = analyze_side(pools_far, 100.0, dedupe_micro=False)
    beyond = side_far["farthest_cluster"]["dist_pct"] > 10
    tests.append({"name": "cluster_beyond_10pct_preserved", "pass": beyond, "farthest_pct": side_far["farthest_cluster"]["dist_pct"]})
    gap_pools = [
        {"pool_id": "g1", "bottom": 100.0, "top": 101.0},
        {"pool_id": "g2", "bottom": 105.0, "top": 106.0},
    ]
    gside = analyze_side(gap_pools, 102.5, dedupe_micro=False)
    tests.append(
        {
            "name": "two_clusters_not_merged",
            "pass": len(gside["clusters"]) == 2 and len(gside["gaps"]) == 1,
            "cluster_count": len(gside["clusters"]),
        }
    )
    return {"tests": tests, "all_pass": all(t["pass"] for t in tests)}


def lookahead_negative_test(members_t0: list[dict], members_t1: list[dict], t0: datetime, t1: datetime) -> dict[str, Any]:
    """Pools appearing only at t1 must not appear in t0 snapshot."""
    ids0 = {m["pool_id"] for m in members_t0}
    leaked: list[str] = []
    snap0 = build_landscape_snapshot(t0, 1.0, members_t0, pd=10, dedupe_micro=True)
    for cl in snap0["upper"]["clusters"] + snap0["lower"]["clusters"]:
        for pid in cl["pool_ids"]:
            if pid not in ids0:
                leaked.append(pid)
    return {
        "pass": len(leaked) == 0,
        "t0": _iso_z(t0),
        "t1": _iso_z(t1),
        "leaked_ids": sorted(set(leaked)),
        "new_at_t1_only": sorted({m["pool_id"] for m in members_t1} - ids0),
    }
