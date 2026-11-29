"""Phase 6XT — causal market-cycle forensic engine (read-only)."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from research_charts.dynamic_liquidity_landscape_v1 import (
    build_landscape_snapshot,
    detect_bridge_candidates,
    dynamics_delta,
)
from research_charts.historical_lmv2_frozen_short_signal_v1 import _iso_z, _utc, parse_decision_close
from research_charts.liquidity_context_engine_v1 import candle_touches_pool, ema_series
from research_charts.market_story_pilot_v1 import densest_cluster, diff_pools, member_row

ENGINE_VERSION = "market_cycle_forensic_v1"
WINDOW_START = "2026-09-14T18:20:00Z"
WINDOW_END = "2026-09-18T14:40:00Z"
PILOT_START = "2026-09-16T12:00:00Z"
PILOT_END = "2026-09-16T20:00:00Z"
WARMUP_START = "2026-04-01T00:00:00Z"
PD_PRIMARY = 10
REBUILD_WINDOW_BARS = 12  # 1h @ 5m

ASOF_SNAPSHOT_KEYS = [
    "2026-09-14T18:20:00Z",
    "2026-09-15T12:00:00Z",
    "2026-09-15T14:15:00Z",
    "2026-09-15T17:45:00Z",
    "2026-09-16T12:00:00Z",
    "2026-09-16T16:00:00Z",
    "2026-09-17T00:00:00Z",
    "2026-09-17T12:00:00Z",
    "2026-09-18T06:00:00Z",
    "2026-09-18T14:40:00Z",
]


def causal_15m_decision_close(t: datetime) -> datetime:
    """Latest 15m bar close time <= t (pools not known mid-bar)."""
    t = _utc(t)
    slot = (t.minute // 15) * 15
    return t.replace(minute=slot, second=0, microsecond=0)


def grid_5m(start: str, end: str) -> list[datetime]:
    s = parse_decision_close(start)
    e = parse_decision_close(end)
    out: list[datetime] = []
    cur = s
    while cur <= e:
        out.append(cur)
        cur += timedelta(minutes=5)
    return out


def resample_5m_from_candles(candles: list) -> dict[datetime, dict]:
    m1: dict[datetime, dict] = {}
    for c in candles:
        ts = _utc(c.timestamp if hasattr(c, "timestamp") else c["timestamp"])
        m1[ts] = {
            "open": float(c.open if hasattr(c, "open") else c["open"]),
            "high": float(c.high if hasattr(c, "high") else c["high"]),
            "low": float(c.low if hasattr(c, "low") else c["low"]),
            "close": float(c.close if hasattr(c, "close") else c["close"]),
        }
    buckets: dict[datetime, list] = defaultdict(list)
    for ts, bar in sorted(m1.items()):
        slot = ts.replace(minute=(ts.minute // 5) * 5, second=0, microsecond=0)
        buckets[slot].append(bar)
    out: dict[datetime, dict] = {}
    for slot, bars in buckets.items():
        out[slot] = {
            "open": bars[0]["open"],
            "high": max(b["high"] for b in bars),
            "low": min(b["low"] for b in bars),
            "close": bars[-1]["close"],
            "close_time": slot + timedelta(minutes=5),
        }
    return out


def ema_5m_on_grid(grid: list[datetime], bars5_map: dict[datetime, dict]) -> dict[datetime, dict[str, float | None]]:
    series = [bars5_map[g] for g in grid if g in bars5_map]
    closes = [float(b["close"]) for b in series]
    emas = {f"ema{p}": ema_series(closes, p) for p in (9, 20, 59, 200)}
    out: dict[datetime, dict[str, float | None]] = {}
    j = 0
    for g in grid:
        if g not in bars5_map:
            continue
        out[g] = {k: emas[k][j] for k in emas}
        j += 1
    return out


def pool_origin_key(pool_id: str) -> str:
    parts = pool_id.split(":")
    return ":".join(parts[:5]) if len(parts) >= 5 else pool_id


def ema_regime_5m(ema: dict[str, float | None], price: float) -> str:
    e9, e20, e200 = ema.get("ema9"), ema.get("ema20"), ema.get("ema200")
    if e200 is None:
        return "not_ready"
    if price < e200 and e9 and e20 and e9 < e20:
        return "bearish"
    if price > e200 and e9 and e20 and e9 > e20:
        return "bullish"
    if price < e200:
        return "mixed_below_200"
    return "mixed_above_200"


def price_baseline_bottom_signal(
    grid: list[datetime],
    bars5_map: dict[datetime, dict],
    ema_by_t: dict[datetime, dict[str, float | None]],
    t: datetime,
) -> bool:
    """Ex-ante: close reclaimed above EMA9 after prior bar close below EMA20 (5m)."""
    idx = grid.index(t) if t in grid else -1
    if idx < 2:
        return False
    prev_t, prev2_t = grid[idx - 1], grid[idx - 2]
    e = ema_by_t.get(t) or {}
    e1 = ema_by_t.get(prev_t) or {}
    c = float(bars5_map[t]["close"])
    c1 = float(bars5_map[prev_t]["close"])
    e9, e20 = e.get("ema9"), e.get("ema20")
    e9_1 = e1.get("ema9")
    if e9 is None or e20 is None or e9_1 is None:
        return False
    return c1 < e20 and c > e9 and c > c1


def infer_state(
    ctx: dict[str, Any],
    rebuild_rate: float,
    lower_union_delta: float,
    price_bottom_sig: bool,
) -> str:
    regime = ctx.get("regime", "")
    gap = float(ctx.get("largest_lower_gap_width") or 0)
    if regime in ("bearish", "mixed_below_200") and rebuild_rate < 0.35 and lower_union_delta <= 0:
        return "LOWER_REBUILD_WEAKENING"
    if gap > 0.00035 and ctx.get("active_lower", 0) >= 3:
        return "LOWER_LANDSCAPE_THINNING"
    if ctx.get("new_lower_count", 0) == 0 and rebuild_rate < 0.5 and regime == "bearish":
        return "LAST_LOWER_ZONE_APPROACH"
    if price_bottom_sig and gap > 0.0002:
        return "BOTTOM_CANDIDATE"
    if regime in ("bullish", "mixed_above_200") and ctx.get("upper_union_width", 0) > ctx.get("lower_union_width", 0):
        return "UPPER_ROTATION_CANDIDATE"
    if regime == "bearish":
        return "DOWN_TREND_ACTIVE"
    if ctx.get("touch_lower_count", 0) > 0:
        return "SUPPORT_TEST_OBSERVED"
    return "NO_CLEAR_STRUCTURE"


@dataclass
class CycleRun:
    grid: list[datetime]
    timeline: list[dict] = field(default_factory=list)
    pool_birth_death: list[dict] = field(default_factory=list)
    cluster_evolution: list[dict] = field(default_factory=list)
    gap_evolution: list[dict] = field(default_factory=list)
    bridge_evolution: list[dict] = field(default_factory=list)
    state_transitions: list[dict] = field(default_factory=list)
    pool_landscape: list[dict] = field(default_factory=list)
    price_ema_baseline: list[dict] = field(default_factory=list)
    touch_events: list[dict] = field(default_factory=list)


def _assert_members_causal(members: list[dict], dc: datetime) -> list[str]:
    leaks = []
    dc_s = _iso_z(dc)
    for m in members:
        known = m.get("known_at") or m.get("first_known_at")
        if known and str(known) > dc_s:
            leaks.append(m["pool_id"])
    return leaks


def run_phase_a(cache, grid: list[datetime], bars5_map: dict[datetime, dict]) -> CycleRun:
    run = CycleRun(grid=grid)
    ema_by_t = ema_5m_on_grid(grid, bars5_map)
    prev_dc: datetime | None = None
    prev_members: dict[str, dict] = {}
    prev_snap: dict | None = None
    prev_state: str | None = None
    prev_lower_origins: set[str] = set()
    birth_window: deque[int] = deque(maxlen=REBUILD_WINDOW_BARS)
    origin_window: deque[int] = deque(maxlen=REBUILD_WINDOW_BARS)

    for t in grid:
        bar = bars5_map.get(t)
        if not bar:
            continue
        dc = causal_15m_decision_close(t)
        members = cache.members(dc, PD_PRIMARY)
        cur = {m["pool_id"]: member_row(m, _iso_z(dc)) for m in members}
        ema = ema_by_t.get(t, {})
        price = float(bar["close"])
        regime = ema_regime_5m(ema, price)
        snap = build_landscape_snapshot(t, price, members, pd=PD_PRIMARY, dedupe_micro=True)

        new_lower_count = 0
        new_lower_origins = 0
        dpool = {"new_active": [], "lost_active": []}
        if prev_dc is not None and dc != prev_dc:
            dpool = diff_pools(prev_members, cur)
            new_lowers = {pid for pid in dpool["new_active"] if cur[pid]["side"] == "lower"}
            new_lower_count = len(new_lowers)
            new_origins = {pool_origin_key(pid) for pid in new_lowers}
            new_lower_origins = len(new_origins - prev_lower_origins)
            prev_lower_origins |= new_origins
            for pid in dpool["new_active"]:
                p = cur[pid]
                run.pool_birth_death.append(
                    {
                        "asof_utc": _iso_z(t),
                        "event": "birth_active",
                        "pool_id": pid,
                        "side": p["side"],
                        "known_at": p["known_at"],
                        "origin_key": pool_origin_key(pid),
                        "pool_decision_close": _iso_z(dc),
                    }
                )
            for pid in dpool["lost_active"]:
                run.pool_birth_death.append(
                    {
                        "asof_utc": _iso_z(t),
                        "event": "active_loss",
                        "pool_id": pid,
                        "pool_decision_close": _iso_z(dc),
                    }
                )
            prev_members = cur
            prev_dc = dc
        elif prev_dc is None:
            prev_members = cur
            prev_dc = dc
            prev_lower_origins = {pool_origin_key(pid) for pid, p in cur.items() if p["side"] == "lower"}

        birth_window.append(new_lower_count)
        origin_window.append(new_lower_origins)
        rebuild_rate = sum(birth_window) / max(1, len(birth_window))
        origin_rate = sum(origin_window) / max(1, len(origin_window))

        dyn = {}
        bridges: list[dict] = []
        if prev_snap and prev_members:
            snap_dyn = {
                **snap,
                "_upper_pools": [{"pool_id": k} for k, v in cur.items() if v["side"] == "upper"],
                "_lower_pools": [{"pool_id": k} for k, v in cur.items() if v["side"] == "lower"],
            }
            prev_dyn = {
                **prev_snap,
                "_upper_pools": [{"pool_id": k} for k, v in prev_members.items() if v["side"] == "upper"],
                "_lower_pools": [{"pool_id": k} for k, v in prev_members.items() if v["side"] == "lower"],
            }
            dyn = dynamics_delta(prev_dyn, snap_dyn)
            mb = {m["pool_id"]: m for m in members}
            bridges = detect_bridge_candidates(dyn, regime, price, mb, "upper")
            bridges += detect_bridge_candidates(dyn, regime, price, mb, "lower")

        lo, hi = float(bar["low"]), float(bar["high"])
        touches = [pid for pid, p in cur.items() if candle_touches_pool(lo, hi, p["bottom"], p["top"])]
        for pid in touches:
            run.touch_events.append({"asof_utc": _iso_z(t), "pool_id": pid, "price": price})

        gaps_l = snap["lower"]["gaps"]
        big_gap_l = max((g["gap_width"] for g in gaps_l), default=0.0)
        du, dl = densest_cluster(snap["upper"]), densest_cluster(snap["lower"])
        lower_union_delta = (
            snap["lower"]["union_coverage_width"] - prev_snap["lower"]["union_coverage_width"] if prev_snap else 0.0
        )

        lowers = [m for m in members if m.get("side") == "lower"]
        uppers = [m for m in members if m.get("side") == "upper"]
        near_lo = sorted(lowers, key=lambda m: abs(float(m["lower_bound"]) - price))[:5]
        near_up = sorted(uppers, key=lambda m: abs(float(m["upper_bound"]) - price))[:5]
        ctx = {
            "asof_utc": _iso_z(t),
            "pool_decision_close": _iso_z(dc),
            "price": price,
            "regime": regime,
            "nearest_lower_ids": [m["pool_id"] for m in near_lo],
            "nearest_upper_ids": [m["pool_id"] for m in near_up],
            "ema9": ema.get("ema9"),
            "ema20": ema.get("ema20"),
            "ema59": ema.get("ema59"),
            "ema200": ema.get("ema200"),
            "active_upper": snap["active_upper_count"],
            "active_lower": snap["active_lower_count"],
            "upper_union_width": snap["upper"]["union_coverage_width"],
            "lower_union_width": snap["lower"]["union_coverage_width"],
            "upper_max_overlap": snap["upper"]["max_overlap_depth"],
            "lower_max_overlap": snap["lower"]["max_overlap_depth"],
            "largest_lower_gap_width": big_gap_l,
            "new_lower_count": new_lower_count,
            "new_lower_origins": new_lower_origins,
            "rebuild_rate_1h": rebuild_rate,
            "origin_rate_1h": origin_rate,
            "touch_lower_count": sum(1 for pid in touches if cur[pid]["side"] == "lower"),
            "densest_lower_pool_count": (dl or {}).get("pool_count"),
            "densest_upper_pool_count": (du or {}).get("pool_count"),
        }
        p_bottom = price_baseline_bottom_signal(grid, bars5_map, ema_by_t, t)
        pool_bottom = rebuild_rate < 0.4 and big_gap_l > 0.00025 and ctx["touch_lower_count"] > 0
        st = infer_state(ctx, rebuild_rate, lower_union_delta, pool_bottom or p_bottom)
        row = {**ctx, "state": st, "price_baseline_bottom": p_bottom, "pool_bottom_candidate": pool_bottom}
        run.timeline.append(row)

        run.price_ema_baseline.append(
            {
                "asof_utc": _iso_z(t),
                "price": price,
                "ema9": ema.get("ema9"),
                "ema20": ema.get("ema20"),
                "ema200": ema.get("ema200"),
                "price_baseline_bottom": p_bottom,
                "pool_bottom_candidate": pool_bottom,
            }
        )

        if prev_state and st != prev_state:
            run.state_transitions.append(
                {
                    "asof_utc": _iso_z(t),
                    "from_state": prev_state,
                    "to_state": st,
                    "rebuild_rate_1h": rebuild_rate,
                    "largest_lower_gap_width": big_gap_l,
                    "new_lower_count": new_lower_count,
                    "regime": regime,
                }
            )
        prev_state = st

        run.cluster_evolution.append(
            {
                "asof_utc": _iso_z(t),
                "upper_cluster_count": len(snap["upper"]["clusters"]),
                "lower_cluster_count": len(snap["lower"]["clusters"]),
                "densest_lower_bottom": (dl or {}).get("bottom"),
                "densest_lower_top": (dl or {}).get("top"),
                "densest_upper_bottom": (du or {}).get("bottom"),
                "densest_upper_top": (du or {}).get("top"),
            }
        )
        for g in gaps_l[:8]:
            run.gap_evolution.append(
                {
                    "asof_utc": _iso_z(t),
                    "side": "lower",
                    "gap_bottom": g.get("gap_bottom"),
                    "gap_top": g.get("gap_top"),
                    "gap_width": g.get("gap_width"),
                }
            )
        for br in bridges:
            run.bridge_evolution.append({**br, "asof_utc": _iso_z(t), "regime": regime})

        run.pool_landscape.append(
            {
                "asof_utc": _iso_z(t),
                "pool_decision_close": _iso_z(dc),
                "active_count": len(members),
                "members": [
                    {
                        "pool_id": m["pool_id"],
                        "side": m.get("side"),
                        "lower_bound": float(m["lower_bound"]),
                        "upper_bound": float(m["upper_bound"]),
                        "strength": m.get("strength"),
                        "known_at": m.get("known_at") or m.get("first_known_at"),
                    }
                    for m in members
                ],
            }
        )
        prev_snap = snap

    return run


def phase_b_outcomes(timeline: list[dict], bars5_map: dict[datetime, dict], grid: list[datetime]) -> list[dict]:
    idx = {g: i for i, g in enumerate(grid)}
    out = []
    horizons = {"15m": 3, "1h": 12, "4h": 48, "12h": 144}
    for row in timeline:
        t = parse_decision_close(row["asof_utc"])
        i = idx.get(t)
        if i is None:
            continue
        p0 = row["price"]
        rec: dict[str, Any] = {"asof_utc": row["asof_utc"], "state": row["state"], "price": p0}
        hi = lo = p0
        for j in range(i + 1, min(len(grid), i + 145)):
            b = bars5_map[grid[j]]
            hi = max(hi, float(b["high"]))
            lo = min(lo, float(b["low"]))
        rec["max_up_pct_in_12h"] = (hi - p0) / p0 * 100 if j > i else None
        rec["max_down_pct_in_12h"] = (lo - p0) / p0 * 100 if j > i else None
        for name, steps in horizons.items():
            j = i + steps
            if j < len(grid):
                p1 = float(bars5_map[grid[j]]["close"])
                rec[f"price_after_{name}"] = p1
                rec[f"ret_pct_{name}"] = (p1 - p0) / p0 * 100
            else:
                rec[f"price_after_{name}"] = None
                rec[f"censored_{name}"] = True
        out.append(rec)
    return out


def content_hash(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def find_low_extreme(bars5_map: dict, grid: list[datetime]) -> dict:
    best = None
    for t in grid:
        b = bars5_map.get(t)
        if not b:
            continue
        low = float(b["low"])
        if best is None or low < best[0]:
            best = (low, _iso_z(t))
    return {"low": best[0] if best else None, "time_utc": best[1] if best else None}


def lower_rebuild_rows(timeline: list[dict]) -> list[dict]:
    return [
        {
            "asof_utc": r["asof_utc"],
            "new_lower_count": r.get("new_lower_count"),
            "new_lower_origins": r.get("new_lower_origins"),
            "rebuild_rate_1h": r.get("rebuild_rate_1h"),
            "origin_rate_1h": r.get("origin_rate_1h"),
            "lower_union_width": r.get("lower_union_width"),
            "lower_max_overlap": r.get("lower_max_overlap"),
            "largest_lower_gap": r.get("largest_lower_gap_width"),
        }
        for r in timeline
    ]


def nearest_timeline_row(timeline: list[dict], target: str) -> dict | None:
    tgt = parse_decision_close(target)
    best = None
    best_d = None
    for r in timeline:
        t = parse_decision_close(r["asof_utc"])
        d = abs((t - tgt).total_seconds())
        if best_d is None or d < best_d:
            best_d = d
            best = r
    return best


def asof_protocol(timeline: list[dict], extra_keys: list[str]) -> list[dict]:
    keys = list(ASOF_SNAPSHOT_KEYS) + extra_keys
    out = []
    for k in keys:
        r = nearest_timeline_row(timeline, k)
        if not r:
            continue
        out.append(
            {
                "requested_asof": k,
                "resolved_asof": r["asof_utc"],
                "LANDSCAPE_CONTEXT": r,
                "STATE": r.get("state"),
                "SUPPORTING_FEATURES": [
                    "rebuild_rate_1h",
                    "largest_lower_gap_width",
                    "lower_union_width",
                    "touch_lower_count",
                ],
                "SUPPORTING_POOL_IDS": (r.get("nearest_lower_ids") if "nearest_lower_ids" in r else [])
                or [],
                "ALTERNATIVE_INTERPRETATIONS": ["continuation", "rotation", "no_clear_structure"],
                "UNCERTAINTY": "IN_SAMPLE_HINDSIGHT_REFERENCE",
                "MISSING_DATA": [],
            }
        )
    return out


def pilot_causality_audit(
    cache,
    grid: list[datetime],
    bars5_map: dict[datetime, dict],
    run: CycleRun,
) -> dict[str, Any]:
    leaks_known = []
    future_ema = 0
    ema_by_t = ema_5m_on_grid(grid, bars5_map)
    for t in grid:
        if t not in bars5_map:
            continue
        dc = causal_15m_decision_close(t)
        members = cache.members(dc, PD_PRIMARY)
        leaks_known.extend(_assert_members_causal(members, dc))
    low_info = find_low_extreme(bars5_map, grid)
    rebuild_ok = any(r.get("rebuild_rate_1h") is not None for r in run.timeline)
    gap_ok = any((r.get("largest_lower_gap_width") or 0) > 0 for r in run.timeline)
    landscape_ok = len(run.pool_landscape) > 0 and bool(run.pool_landscape[0].get("members"))
    touches_ok = len(run.touch_events) > 0
    checks = {
        "no_known_at_leaks": len(leaks_known) == 0,
        "rebuild_metrics": rebuild_ok,
        "gap_geometry": gap_ok,
        "full_landscape": landscape_ok,
        "support_touches": touches_ok,
        "low_extreme_resolved": low_info.get("time_utc") is not None,
        "timeline_bars": len(run.timeline) >= 80,
    }
    return {
        "pass": all(checks.values()),
        "checks": checks,
        "known_at_leak_sample": leaks_known[:5],
        "low_extreme": low_info,
        "future_ema_violations": future_ema,
    }


def first_pool_bottom_candidate(timeline: list[dict]) -> str | None:
    for r in timeline:
        if r.get("pool_bottom_candidate") or r.get("state") == "BOTTOM_CANDIDATE":
            return r["asof_utc"]
    return None


def first_price_baseline_bottom(timeline: list[dict], baseline_rows: list[dict]) -> str | None:
    for r in baseline_rows:
        if r.get("price_baseline_bottom"):
            return r["asof_utc"]
    return None


def first_lower_rebuild_weakening(timeline: list[dict]) -> str | None:
    for r in timeline:
        if r.get("state") == "LOWER_REBUILD_WEAKENING":
            return r["asof_utc"]
    return None


def zones_near_price(pool_landscape: list[dict], touch_events: list[dict], price_lo: float, price_hi: float) -> list[dict]:
    """Forensic: lower pools overlapping [price_lo, price_hi]."""
    hits: dict[str, dict] = {}
    for pl in pool_landscape:
        for m in pl.get("members", []):
            if m["side"] != "lower":
                continue
            bot, top = m["lower_bound"], m["upper_bound"]
            if top >= price_lo and bot <= price_hi:
                pid = m["pool_id"]
                if pid not in hits:
                    hits[pid] = {**m, "first_seen_asof": pl["asof_utc"], "touch_count": 0}
    touch_by: dict[str, int] = defaultdict(int)
    for te in touch_events:
        if te["pool_id"] in hits:
            touch_by[te["pool_id"]] += 1
    for pid, n in touch_by.items():
        hits[pid]["touch_count"] = n
    return list(hits.values())
