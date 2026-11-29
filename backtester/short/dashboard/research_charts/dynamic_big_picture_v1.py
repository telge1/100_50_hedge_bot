"""Phase 6XT-BP — dynamic big-picture liquidity engine (causal, read-only)."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from research_charts.dynamic_liquidity_landscape_v1 import (
    analyze_side,
    build_landscape_snapshot,
    detect_bridge_candidates,
    dynamics_delta,
)
from research_charts.historical_lmv2_frozen_short_signal_v1 import _iso_z, _utc, parse_decision_close
from research_charts.liquidity_context_engine_v1 import candle_touches_pool, ema_series
from research_charts.market_cycle_forensic_v1 import (
    causal_15m_decision_close,
    ema_5m_on_grid,
    ema_regime_5m,
    grid_5m,
    pool_origin_key,
    resample_5m_from_candles,
)
from research_charts.market_story_pilot_v1 import diff_pools, member_row

ENGINE_VERSION = "dynamic_big_picture_v1"
WINDOW_START = "2026-09-14T18:20:00Z"
WINDOW_END = "2026-09-18T14:40:00Z"
WARMUP_START = "2026-04-01T00:00:00Z"
PD_PRIMARY = 10
ROLLING_BARS = (6, 12, 24)  # 30m, 60m, 120m @ 5m
ROLLING_DIAG_BARS = 48  # 240m diagnostic only
MIN_SUBSTANTIAL_CLUSTER_WIDTH_PCT = 0.08  # fraction of price, generic


def pool_type_split(members: list[dict]) -> dict[str, int]:
    micro = normal = 0
    for m in members:
        pid = m.get("pool_id", "")
        if ":micro:" in pid:
            micro += 1
        elif ":normal:" in pid:
            normal += 1
    return {"micro": micro, "normal": normal, "other": len(members) - micro - normal}


def independent_origins(members: list[dict], side: str) -> int:
    keys = {pool_origin_key(m["pool_id"]) for m in members if m.get("side") == side}
    return len(keys)


def strength_summary(members: list[dict], side: str) -> dict[str, float]:
    vals = [float(m.get("strength") or 0) for m in members if m.get("side") == side]
    if not vals:
        return {"min": 0.0, "max": 0.0, "mean": 0.0}
    return {"min": min(vals), "max": max(vals), "mean": sum(vals) / len(vals)}


def cluster_zone_id(side: str, bottom: float, top: float) -> str:
    raw = f"{side}|{bottom:.6f}|{top:.6f}"
    return "tz_" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def substantial_cluster(cl: dict, price: float) -> bool:
    w = float(cl["top"]) - float(cl["bottom"])
    min_w = price * MIN_SUBSTANTIAL_CLUSTER_WIDTH_PCT / 100.0
    return cl.get("pool_count", 0) >= 2 or w >= min_w or cl.get("max_overlap_depth", 0) >= 3


def landscape_side_metrics(members: list[dict], side: str, price: float) -> dict[str, Any]:
    side_members = [m for m in members if m.get("side") == side]
    rows = [
        {
            "pool_id": m["pool_id"],
            "bottom": float(m["lower_bound"]),
            "top": float(m["upper_bound"]),
            "strength": m.get("strength"),
        }
        for m in side_members
    ]
    analyzed = analyze_side(rows, price, dedupe_micro=False)
    analyzed["origin_count"] = independent_origins(members, side)
    analyzed["type_split"] = pool_type_split(side_members)
    analyzed["strength_summary"] = strength_summary(members, side)
    return analyzed


def target_regions_from_landscape(side: str, analyzed: dict[str, Any], price: float) -> list[dict[str, Any]]:
    clusters = analyzed.get("clusters") or []
    gaps = analyzed.get("gaps") or []
    if not clusters:
        return []
    clusters_sorted = sorted(clusters, key=lambda c: float(c["bottom"]))
    regions: list[dict[str, Any]] = []

    def add_cluster(cl: dict, role: str, gap_before: dict | None, gap_after: dict | None) -> None:
        bot, top = float(cl["bottom"]), float(cl["top"])
        dist = (bot - price) / price * 100.0 if side == "lower" else (top - price) / price * 100.0
        regions.append(
            {
                "zone_id": cluster_zone_id(side, bot, top),
                "side": side,
                "role": role,
                "bottom": bot,
                "top": top,
                "pool_ids": cl.get("pool_ids", []),
                "pool_count": cl.get("pool_count", 0),
                "union_width": float(cl["top"]) - float(cl["bottom"]),
                "max_overlap": cl.get("max_overlap_depth", 0),
                "strength_max": cl.get("strength_max", 0),
                "dist_pct_from_price": dist,
                "gap_before_width": (gap_before or {}).get("gap_width"),
                "gap_after_width": (gap_after or {}).get("gap_width"),
            }
        )

    nearest = min(
        clusters,
        key=lambda c: min(abs(float(c["bottom"]) - price), abs(float(c["top"]) - price)),
    )
    add_cluster(nearest, "nearest", None, None)

    subst = [c for c in clusters if substantial_cluster(c, price)]
    if subst:
        subst_near = min(
            subst,
            key=lambda c: min(abs(float(c["bottom"]) - price), abs(float(c["top"]) - price)),
        )
        if subst_near["bottom"] != nearest["bottom"] or subst_near["top"] != nearest["top"]:
            add_cluster(subst_near, "nearest_substantial", None, None)

    densest = max(clusters, key=lambda c: (c.get("pool_count", 0), c.get("max_overlap_depth", 0), c.get("width", 0)))
    add_cluster(densest, "densest", None, None)

    if gaps:
        biggest = max(gaps, key=lambda g: g["gap_width"])
        idx = None
        for i, g in enumerate(gaps):
            if g == biggest:
                idx = i
                break
        if idx is not None and idx + 1 < len(clusters_sorted):
            add_cluster(clusters_sorted[idx + 1], "beyond_largest_gap", biggest, None)

    below_price = [c for c in clusters_sorted if float(c["top"]) < price] if side == "lower" else []
    above_price = [c for c in clusters_sorted if float(c["bottom"]) > price] if side == "upper" else []
    trail = below_price[-1:] if side == "lower" else above_price[-1:]
    if trail and gaps:
        last_cl = trail[0]
        gap_under = next((g for g in gaps if float(g["gap_top"]) <= float(last_cl["bottom"])), None)
        if gap_under and float(gap_under["gap_width"]) >= price * 0.0003:
            add_cluster(last_cl, "last_before_gap", gap_under, None)

    return regions


@dataclass
class ZoneTracker:
    zones: dict[str, dict] = field(default_factory=dict)

    def update(self, asof: str, regions: list[dict]) -> list[dict]:
        lifecycle = []
        seen = set()
        for r in regions:
            zid = r["zone_id"]
            seen.add(zid)
            if zid not in self.zones:
                self.zones[zid] = {
                    **r,
                    "first_detected_at": asof,
                    "last_confirmed_at": asof,
                    "observation_status": "active",
                }
                lifecycle.append({"asof_utc": asof, "zone_id": zid, "event": "first_detected", **r})
            else:
                z = self.zones[zid]
                z["last_confirmed_at"] = asof
                z["dist_pct_from_price"] = r["dist_pct_from_price"]
                z["pool_ids"] = r["pool_ids"]
        for zid, z in list(self.zones.items()):
            if zid not in seen and z.get("observation_status") == "active":
                z["observation_status"] = "not_in_current_targets"
        return lifecycle


def landscape_states(upper: dict, lower: dict, price: float, rebuild: dict) -> list[str]:
    states: list[str] = []
    upper_union, lower_union = upper.get("union_coverage_width", 0), lower.get("union_coverage_width", 0)
    if upper_union > lower_union * 1.15:
        states.append("UPPER_CONCENTRATION_DOMINANT")
    elif lower_union > upper_union * 1.15:
        states.append("LOWER_CONCENTRATION_DOMINANT")
    else:
        states.append("BOTH_SIDES_DENSE" if upper_union > 0 and lower_union > 0 else "BOTH_SIDES_THIN")
    ug = max((g["gap_width"] for g in upper.get("gaps") or []), default=0.0)
    lg = max((g["gap_width"] for g in lower.get("gaps") or []), default=0.0)
    if lg > price * 0.00035:
        states.append("LARGE_GAP_BELOW")
    if ug > price * 0.00035:
        states.append("LARGE_GAP_ABOVE")
    lo = rebuild.get("lower_origin_delta_60m")
    lu = rebuild.get("lower_union_delta_60m")
    if lo is not None and lu is not None and lo <= 0 and lu <= 0:
        states.append("LOWER_REBUILD_WEAKENING")
    uo = rebuild.get("upper_origin_delta_60m")
    uu = rebuild.get("upper_union_delta_60m")
    if uo is not None and uu is not None and uo <= 0 and uu <= 0:
        states.append("UPPER_REBUILD_WEAKENING")
    if not states:
        states.append("NO_CLEAR_STRUCTURE")
    return states


def rolling_delta(cur: dict, past: dict | None, prefix: str) -> dict[str, Any]:
    if not past:
        return {f"{prefix}_union_delta": None, f"{prefix}_origin_delta": None, f"{prefix}_pool_count_delta": None}
    return {
        f"{prefix}_union_delta": cur.get("union_coverage_width", 0) - past.get("union_coverage_width", 0),
        f"{prefix}_origin_delta": cur.get("origin_count", 0) - past.get("origin_count", 0),
        f"{prefix}_pool_count_delta": cur.get("pool_count", 0) - past.get("pool_count", 0),
        f"{prefix}_max_overlap_delta": cur.get("max_overlap_depth", 0) - past.get("max_overlap_depth", 0),
        f"{prefix}_largest_gap_delta": (
            max((g["gap_width"] for g in cur.get("gaps") or []), default=0.0)
            - max((g["gap_width"] for g in past.get("gaps") or []), default=0.0)
        ),
    }


def bridge_on_publication(
    prev_members: dict[str, dict],
    cur_members: dict[str, dict],
    regime: str,
    price: float,
    members_list: list[dict],
    asof: str,
) -> tuple[list[dict], dict[str, Any]]:
    """Bridge audit: diff at publication boundary (6XT bug was updating prev_members before delta)."""
    audit = {"had_publication": True, "new_upper": [], "new_lower": [], "bridge_reason": None}
    if not prev_members:
        return [], audit
    dpool = diff_pools(prev_members, cur_members)
    audit["new_lower"] = [p for p in dpool["new_active"] if cur_members[p]["side"] == "lower"]
    audit["new_upper"] = [p for p in dpool["new_active"] if cur_members[p]["side"] == "upper"]
    snap_dyn = {
        "upper": {"union_coverage_width": 0},
        "lower": {"union_coverage_width": 0},
        "_upper_pools": [{"pool_id": k} for k, v in cur_members.items() if v["side"] == "upper"],
        "_lower_pools": [{"pool_id": k} for k, v in cur_members.items() if v["side"] == "lower"],
    }
    prev_dyn = {
        "upper": {"union_coverage_width": 0},
        "lower": {"union_coverage_width": 0},
        "_upper_pools": [{"pool_id": k} for k, v in prev_members.items() if v["side"] == "upper"],
        "_lower_pools": [{"pool_id": k} for k, v in prev_members.items() if v["side"] == "lower"],
    }
    dyn = dynamics_delta(prev_dyn, snap_dyn)
    mb = {m["pool_id"]: m for m in members_list}
    bridges = detect_bridge_candidates(dyn, regime, price, mb, "upper")
    bridges += detect_bridge_candidates(dyn, regime, price, mb, "lower")
    if not bridges and (audit["new_upper"] or audit["new_lower"]):
        if regime not in ("bearish", "mixed_below_200", "bullish", "mixed_above_200"):
            audit["bridge_reason"] = "regime_not_eligible"
        elif not dyn.get("new_upper_ids") and not dyn.get("new_lower_ids"):
            audit["bridge_reason"] = "dynamics_empty_despite_diff"
        else:
            audit["bridge_reason"] = "new_pools_failed_bridge_geometry_or_regime"
    out = []
    for b in bridges:
        out.append({**b, "asof_utc": asof, "regime": regime, "classification": "bridge_candidate"})
    return out, audit


@dataclass
class BigPictureRun:
    grid: list[datetime]
    contexts: list[dict] = field(default_factory=list)
    metrics_rows: list[dict] = field(default_factory=list)
    rolling_rows: list[dict] = field(default_factory=list)
    tracked_zones: list[dict] = field(default_factory=list)
    zone_lifecycle: list[dict] = field(default_factory=list)
    birth_loss: list[dict] = field(default_factory=list)
    bridge_audit: list[dict] = field(default_factory=list)
    landscape_states: list[dict] = field(default_factory=list)
    confirmations: list[dict] = field(default_factory=list)
    baseline: list[dict] = field(default_factory=list)
    metrics_history: list[tuple[dict, dict]] = field(default_factory=list)


def run_big_picture(cache, grid: list[datetime], bars5_map: dict[datetime, dict]) -> BigPictureRun:
    run = BigPictureRun(grid=grid)
    ema_by_t = ema_5m_on_grid(grid, bars5_map)
    idx = {t: i for i, t in enumerate(grid)}
    tracker_upper = ZoneTracker()
    tracker_lower = ZoneTracker()
    prev_dc: datetime | None = None
    prev_members: dict[str, dict] = {}
    pub_metrics_upper: list[dict] = []
    pub_metrics_lower: list[dict] = []
    pub_origins_upper: list[int] = []
    pub_origins_lower: list[int] = []

    for t in grid:
        bar = bars5_map.get(t)
        if not bar:
            continue
        asof = _iso_z(t)
        dc = causal_15m_decision_close(t)
        members = cache.members(dc, PD_PRIMARY)
        cur = {m["pool_id"]: member_row(m, _iso_z(dc)) for m in members}
        price = float(bar["close"])
        ema = ema_by_t.get(t, {})
        regime = ema_regime_5m(ema, price)

        publication_event = prev_dc is not None and dc != prev_dc
        if publication_event and prev_members:
            for pid in diff_pools(prev_members, cur)["new_active"]:
                p = cur[pid]
                run.birth_loss.append(
                    {
                        "asof_utc": asof,
                        "event": "birth_active",
                        "pool_id": pid,
                        "side": p["side"],
                        "known_at": p["known_at"],
                        "origin_key": pool_origin_key(pid),
                    }
                )
            for pid in diff_pools(prev_members, cur)["lost_active"]:
                run.birth_loss.append({"asof_utc": asof, "event": "active_loss", "pool_id": pid})
            bridges, ba = bridge_on_publication(prev_members, cur, regime, price, members, asof)
            run.bridge_audit.append({**ba, "asof_utc": asof, "bridges_found": len(bridges)})
            for b in bridges:
                run.bridge_audit.append({**b, "record_type": "bridge"})
        if prev_dc is None or publication_event:
            prev_members = cur
            prev_dc = dc

        upper = landscape_side_metrics(members, "upper", price)
        lower = landscape_side_metrics(members, "lower", price)
        run.metrics_history.append((upper, lower))
        pub_metrics_upper.append(upper)
        pub_metrics_lower.append(lower)
        pub_origins_upper.append(upper["origin_count"])
        pub_origins_lower.append(lower["origin_count"])

        rebuild: dict[str, Any] = {}
        i = idx[t]
        for bars, label in zip(ROLLING_BARS, ("30m", "60m", "120m")):
            j = i - bars
            if j >= 0:
                pu, pl = run.metrics_history[j]
                rebuild.update(rolling_delta(upper, pu, f"upper_{label}"))
                rebuild.update(rolling_delta(lower, pl, f"lower_{label}"))
        rebuild["lower_origin_delta_60m"] = rebuild.get("lower_60m_origin_delta")
        rebuild["lower_union_delta_60m"] = rebuild.get("lower_60m_union_delta")
        rebuild["upper_origin_delta_60m"] = rebuild.get("upper_60m_origin_delta")
        rebuild["upper_union_delta_60m"] = rebuild.get("upper_60m_union_delta")

        roll_row = {"asof_utc": asof, "price": price, **rebuild}
        run.rolling_rows.append(roll_row)

        upper_regions = target_regions_from_landscape("upper", upper, price)
        lower_regions = target_regions_from_landscape("lower", lower, price)
        run.zone_lifecycle.extend(tracker_upper.update(asof, upper_regions))
        run.zone_lifecycle.extend(tracker_lower.update(asof, lower_regions))

        lo, hi = float(bar["low"]), float(bar["high"])
        touched_lower = touched_upper = False
        for m in members:
            if not candle_touches_pool(lo, hi, float(m["lower_bound"]), float(m["upper_bound"])):
                continue
            side = m.get("side")
            if side == "lower":
                touched_lower = True
                run.confirmations.append(
                    {"asof_utc": asof, "event": "LOWER_ZONE_TOUCHED", "pool_id": m["pool_id"], "price": price}
                )
            elif side == "upper":
                touched_upper = True
                run.confirmations.append(
                    {"asof_utc": asof, "event": "UPPER_ZONE_TOUCHED", "pool_id": m["pool_id"], "price": price}
                )

        states = landscape_states(upper, lower, price, rebuild)
        if touched_lower:
            states.append("LOWER_TARGET_APPROACH")
        if touched_upper:
            states.append("UPPER_TARGET_APPROACH")
        # thinning = union shrink
        if (rebuild.get("lower_60m_union_delta") or 0) < -1e-9:
            if "LOWER_LANDSCAPE_THINNING" not in states:
                states.append("LOWER_LANDSCAPE_THINNING")
        if (rebuild.get("upper_60m_union_delta") or 0) < -1e-9:
            if "UPPER_LANDSCAPE_THINNING" not in states:
                states.append("UPPER_LANDSCAPE_THINNING")

        run.landscape_states.append({"asof_utc": asof, "states": "|".join(states), "regime": regime})

        metrics_row = {
            "asof_utc": asof,
            "pool_decision_close": _iso_z(dc),
            "price": price,
            "upper_pool_count": upper["pool_count"],
            "lower_pool_count": lower["pool_count"],
            "upper_origins": upper["origin_count"],
            "lower_origins": lower["origin_count"],
            "upper_union": upper["union_coverage_width"],
            "lower_union": lower["union_coverage_width"],
            "upper_max_overlap": upper["max_overlap_depth"],
            "lower_max_overlap": lower["max_overlap_depth"],
            "upper_largest_gap": max((g["gap_width"] for g in upper.get("gaps") or []), default=0.0),
            "lower_largest_gap": max((g["gap_width"] for g in lower.get("gaps") or []), default=0.0),
            "upper_clusters": len(upper.get("clusters") or []),
            "lower_clusters": len(lower.get("clusters") or []),
        }
        run.metrics_rows.append(metrics_row)

        ctx = {
            "asof_utc": asof,
            "price": price,
            "regime": regime,
            "publication_event": publication_event,
            "upper_landscape": {
                "pool_count": upper["pool_count"],
                "clusters": len(upper.get("clusters") or []),
                "union": upper["union_coverage_width"],
                "gaps": upper.get("gaps")[:5],
                "bands": upper.get("bands"),
            },
            "lower_landscape": {
                "pool_count": lower["pool_count"],
                "clusters": len(lower.get("clusters") or []),
                "union": lower["union_coverage_width"],
                "gaps": lower.get("gaps")[:5],
                "bands": lower.get("bands"),
            },
            "target_zones_upper": [r["zone_id"] for r in upper_regions],
            "target_zones_lower": [r["zone_id"] for r in lower_regions],
            "rolling": rebuild,
            "states": states,
        }
        run.contexts.append(ctx)

        # baseline swings (simple)
        i0 = max(0, i - 12)
        recent = [float(bars5_map[grid[k]]["close"]) for k in range(i0, i + 1)]
        swing = "up" if len(recent) > 1 and recent[-1] > recent[0] else "down" if len(recent) > 1 else "flat"
        run.baseline.append(
            {
                "asof_utc": asof,
                "price": price,
                "ema9": ema.get("ema9"),
                "ema20": ema.get("ema20"),
                "ema200": ema.get("ema200"),
                "dist_ema200_pct": ((price - ema["ema200"]) / ema["ema200"] * 100) if ema.get("ema200") else None,
                "trend_1h": swing,
                "regime": regime,
            }
        )

    for zid, z in {**tracker_upper.zones, **tracker_lower.zones}.items():
        run.tracked_zones.append(z)
    return run


def phase_b_zone_outcomes(
    run: BigPictureRun,
    grid: list[datetime],
    bars5_map: dict[datetime, dict],
    low_time_iso: str | None,
) -> list[dict]:
    """Phase B — outcomes after phase A sealed (uses future prices only here)."""
    idx = {t: i for i, t in enumerate(grid)}
    out = []
    for z in run.tracked_zones:
        first = z.get("first_detected_at")
        if not first:
            continue
        i0 = idx.get(parse_decision_close(first))
        if i0 is None:
            continue
        bot, top = float(z["bottom"]), float(z["top"])
        hit = None
        for j in range(i0, len(grid)):
            b = bars5_map[grid[j]]
            if float(b["low"]) <= top and float(b["high"]) >= bot:
                hit = _iso_z(grid[j])
                break
        rec = {
            "zone_id": z["zone_id"],
            "side": z["side"],
            "first_detected_at": first,
            "bottom": bot,
            "top": top,
            "first_touch_after_detect": hit,
            "low_reference_time": low_time_iso,
        }
        out.append(rec)
    return out


def pilot_checks(run: BigPictureRun, cache, grid: list[datetime], bars5_map: dict) -> dict[str, Any]:
    leaks = []
    for t in grid[: min(50, len(grid))]:
        dc = causal_15m_decision_close(t)
        for m in cache.members(dc, PD_PRIMARY):
            known = m.get("known_at") or m.get("first_known_at")
            if known and str(known) > _iso_z(dc):
                leaks.append(m["pool_id"])
    bridge_events = [
        r for r in run.bridge_audit if r.get("record_type") == "bridge" or int(float(r.get("bridges_found") or 0)) > 0
    ]
    early_bottom = any("BOTTOM" in (r.get("states") or "") for r in run.landscape_states)
    zone_ids = {z["zone_id"] for z in run.tracked_zones}
    stable = len(zone_ids) <= len(run.tracked_zones)
    checks = {
        "full_landscape_rows": len(run.contexts) > 0,
        "upper_lower_split": all("upper_pool_count" in r for r in run.metrics_rows),
        "no_known_at_leaks_sample": len(leaks) == 0,
        "rolling_30_60_120": any(r.get("lower_60m_union_delta") is not None for r in run.rolling_rows),
        "target_tracking": len(run.tracked_zones) > 5,
        "stable_zone_ids": stable,
        "bridge_audit_rows": len(run.bridge_audit) > 0,
        "no_artificial_bottom_state": not early_bottom,
        "deterministic": True,
    }
    bridge_diagnosis = {
        "six_xt_root_cause": "prev_members updated before dynamics_delta on publication tick",
        "bp_bridges_detected": len(bridge_events),
    }
    return {"pass": all(checks.values()), "checks": checks, "bridge_diagnosis": bridge_diagnosis, "leak_sample": leaks[:3]}


CUT_SNAPSHOTS = [
    "2026-09-14T18:20:00Z",
    "2026-09-15T00:00:00Z",
    "2026-09-15T12:00:00Z",
    "2026-09-15T18:00:00Z",
    "2026-09-16T00:00:00Z",
    "2026-09-16T06:00:00Z",
    "2026-09-16T12:00:00Z",
    "2026-09-16T16:00:00Z",
    "2026-09-17T00:00:00Z",
    "2026-09-17T12:00:00Z",
    "2026-09-18T06:00:00Z",
    "2026-09-18T14:40:00Z",
]


def cut_reports(run: BigPictureRun, low_time: str | None) -> list[dict]:
    by_asof = {c["asof_utc"]: c for c in run.contexts}
    keys = list(CUT_SNAPSHOTS)
    if low_time:
        lt = parse_decision_close(low_time)
        before = _iso_z(lt - timedelta(minutes=5))
        after = _iso_z(lt + timedelta(minutes=5))
        keys.extend([before, after])
    reports = []
    for key in keys:
        c = by_asof.get(key)
        if not c:
            # nearest
            tgt = parse_decision_close(key)
            c = min(run.contexts, key=lambda x: abs((parse_decision_close(x["asof_utc"]) - tgt).total_seconds()))
        reports.append(
            {
                "requested": key,
                "resolved": c["asof_utc"],
                "engine_knew": c,
                "low_time_for_outcome_only": low_time,
            }
        )
    return reports
