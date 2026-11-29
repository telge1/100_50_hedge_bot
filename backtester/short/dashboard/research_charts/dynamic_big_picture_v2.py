"""Phase 6XT-BP-FIX V1 — canonical gaps, logical origins, causal EMA warmup."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from research_charts.dynamic_big_picture_v1 import (
    PD_PRIMARY,
    ROLLING_BARS,
    BigPictureRun,
    ZoneTracker,
    bridge_on_publication,
    landscape_states,
    rolling_delta,
    target_regions_from_landscape,
)
from research_charts.dynamic_big_picture_v1 import run_big_picture as _run_v1_unused  # noqa: F401
from research_charts.dynamic_big_picture_v1 import (
    pool_origin_key as origin_key_bp_v1,
)
from research_charts.historical_lmv2_frozen_short_signal_v1 import _iso_z, parse_decision_close
from research_charts.liquidity_context_engine_v1 import candle_touches_pool, ema_series
from research_charts.market_cycle_forensic_v1 import causal_15m_decision_close, ema_regime_5m
from research_charts.market_story_pilot_v1 import diff_pools, member_row
from research_charts.dynamic_liquidity_landscape_v1 import analyze_side

ENGINE_VERSION = "dynamic_big_picture_v2"
WINDOW_START = "2026-09-14T18:20:00Z"
WINDOW_END = "2026-09-18T14:40:00Z"
WARMUP_START = "2026-04-01T00:00:00Z"

# Audit reference (not used in logic)
REGRESSION_ASOF = "2026-09-14T18:20:00Z"
REGRESSION_LOWER_GAP = 0.002137999999999987
REGRESSION_UPPER_GAP = 0.004826999999999998


def origin_logical_v2_key(pool_id: str) -> str:
    """Logical origin: symbol, tf, side, birth timestamp; micro/normal merged."""
    parts = pool_id.split(":")
    # SSOT: lldv2:SYMBOL:15m:micro|normal:lower|upper:ORIGIN_TS
    if len(parts) >= 6 and parts[0] == "lldv2":
        return f"{parts[0]}:{parts[1]}:{parts[2]}:{parts[4]}:{parts[5]}"
    if len(parts) >= 7:
        return f"{parts[0]}:{parts[1]}:{parts[2]}:{parts[5]}:{parts[6]}"
    return pool_id


def ema_5m_with_warmup(grid: list[datetime], bars5_map: dict[datetime, dict]) -> dict[datetime, dict[str, float | None]]:
    """EMA on full loaded 5m series; lookup values only for research grid."""
    timeline = sorted(bars5_map.keys())
    closes = [float(bars5_map[t]["close"]) for t in timeline]
    emas = {f"ema{p}": ema_series(closes, p) for p in (9, 20, 59, 200)}
    idx = {t: i for i, t in enumerate(timeline)}
    out: dict[datetime, dict[str, float | None]] = {}
    for g in grid:
        if g not in idx:
            continue
        i = idx[g]
        out[g] = {k: emas[k][i] for k in emas}
    return out


def _gap_distance_price(g: dict, price: float) -> float:
    lo, hi = float(g["gap_bottom"]), float(g["gap_top"])
    if price < lo:
        return lo - price
    if price > hi:
        return price - hi
    return 0.0


def canonical_gap_side(analyzed: dict[str, Any], price: float, side: str) -> dict[str, Any]:
    gaps: list[dict] = list(analyzed.get("gaps") or [])
    clusters = analyzed.get("clusters") or []
    clusters_sorted = sorted(clusters, key=lambda c: float(c["bottom"]))

    def pack(g: dict | None, definition: str) -> dict | None:
        if not g:
            return None
        gb, gt = float(g["gap_bottom"]), float(g["gap_top"])
        return {
            "definition": definition,
            "gap_bottom": gb,
            "gap_top": gt,
            "gap_width": float(g["gap_width"]),
            "gap_width_pct": float(g["gap_width"]) / price * 100.0 if price else None,
            "distance_to_gap": _gap_distance_price(g, price),
            "position_vs_price": "below" if gt < price else "above" if gb > price else "straddles",
        }

    landscape_max_g = max(gaps, key=lambda x: x["gap_width"]) if gaps else None
    nearest_g = min(gaps, key=lambda g: _gap_distance_price(g, price)) if gaps else None

    if side == "lower":
        local_pool = [g for g in gaps if float(g["gap_top"]) < price]
    else:
        local_pool = [g for g in gaps if float(g["gap_bottom"]) > price]
    largest_local = max(local_pool, key=lambda x: x["gap_width"]) if local_pool else None

    gap_after_target = None
    if clusters_sorted and gaps:
        if side == "lower":
            below_cls = [c for c in clusters_sorted if float(c["top"]) < price]
            if below_cls:
                ref = below_cls[-1]
                for g in gaps:
                    if float(g["gap_bottom"]) >= float(ref["top"]):
                        gap_after_target = g
                        break
        else:
            above_cls = [c for c in clusters_sorted if float(c["bottom"]) > price]
            if above_cls:
                ref = above_cls[0]
                for g in reversed(gaps):
                    if float(g["gap_top"]) <= float(ref["bottom"]):
                        gap_after_target = g
                        break

    return {
        "side": side,
        "ALL_LANDSCAPE_GAPS": gaps,
        "LANDSCAPE_MAX_GAP": pack(landscape_max_g, "LANDSCAPE_MAX_GAP"),
        "NEAREST_RELEVANT_GAP": pack(nearest_g, "NEAREST_RELEVANT_GAP"),
        "LARGEST_LOCAL_GAP_VS_PRICE": pack(largest_local, "LARGEST_LOCAL_GAP_VS_PRICE"),
        "GAP_AFTER_NEAREST_TARGET_CLUSTER": pack(gap_after_target, "GAP_AFTER_TRACKED_TARGET"),
        "gap_count": len(gaps),
        "cluster_count": len(clusters),
    }


def landscape_side_metrics_v2(members: list[dict], side: str, price: float) -> dict[str, Any]:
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
    pids = [m["pool_id"] for m in side_members]
    analyzed["active_original_id_count"] = len(pids)
    analyzed["active_logical_origin_count"] = len({origin_logical_v2_key(i) for i in pids})
    analyzed["origin_count"] = analyzed["active_logical_origin_count"]
    analyzed["canonical_gaps"] = canonical_gap_side(analyzed, price, side)
    return analyzed


def rolling_delta_v2(cur: dict, past: dict | None, prefix: str) -> dict[str, Any]:
    base = rolling_delta(cur, past, prefix)
    if not past:
        base[f"{prefix}_logical_origin_delta"] = None
        base[f"{prefix}_original_id_delta"] = None
        return base
    base[f"{prefix}_logical_origin_delta"] = cur.get("active_logical_origin_count", 0) - past.get(
        "active_logical_origin_count", 0
    )
    base[f"{prefix}_original_id_delta"] = cur.get("active_original_id_count", 0) - past.get("active_original_id_count", 0)
    return base


@dataclass
class BigPictureRunV2(BigPictureRun):
    gap_landscape: list[dict] = field(default_factory=list)
    logical_origin_rows: list[dict] = field(default_factory=list)


def run_big_picture_v2(cache, grid: list[datetime], bars5_map: dict[datetime, dict]) -> BigPictureRunV2:
    run = BigPictureRunV2(grid=grid)
    ema_by_t = ema_5m_with_warmup(grid, bars5_map)
    idx = {t: i for i, t in enumerate(grid)}
    tracker_upper = ZoneTracker()
    tracker_lower = ZoneTracker()
    prev_dc: datetime | None = None
    prev_members: dict[str, dict] = {}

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
        new_ids: list[str] = []
        lost_ids: list[str] = []
        if publication_event and prev_members:
            dpool = diff_pools(prev_members, cur)
            new_ids = dpool["new_active"]
            lost_ids = dpool["lost_active"]
            for pid in new_ids:
                p = cur[pid]
                run.birth_loss.append(
                    {
                        "asof_utc": asof,
                        "event": "birth_active",
                        "pool_id": pid,
                        "side": p["side"],
                        "known_at": p["known_at"],
                        "origin_key_bp_v1": origin_key_bp_v1(pid),
                        "origin_logical_v2": origin_logical_v2_key(pid),
                    }
                )
            for pid in lost_ids:
                run.birth_loss.append({"asof_utc": asof, "event": "active_loss", "pool_id": pid})
            bridges, ba = bridge_on_publication(prev_members, cur, regime, price, members, asof)
            run.bridge_audit.append({**ba, "asof_utc": asof, "bridges_found": len(bridges)})
            for b in bridges:
                run.bridge_audit.append({**b, "record_type": "bridge"})
        if prev_dc is None or publication_event:
            prev_members = cur
            prev_dc = dc

        upper = landscape_side_metrics_v2(members, "upper", price)
        lower = landscape_side_metrics_v2(members, "lower", price)
        run.metrics_history.append((upper, lower))

        rebuild: dict[str, Any] = {}
        i = idx[t]
        for bars, label in zip(ROLLING_BARS, ("30m", "60m", "120m")):
            j = i - bars
            if j >= 0:
                pu, pl = run.metrics_history[j]
                rebuild.update(rolling_delta_v2(upper, pu, f"upper_{label}"))
                rebuild.update(rolling_delta_v2(lower, pl, f"lower_{label}"))
        rebuild["lower_logical_origin_delta_60m"] = rebuild.get("lower_60m_logical_origin_delta")
        rebuild["upper_logical_origin_delta_60m"] = rebuild.get("upper_60m_logical_origin_delta")

        run.rolling_rows.append({"asof_utc": asof, "price": price, **rebuild})

        upper_regions = target_regions_from_landscape("upper", upper, price)
        lower_regions = target_regions_from_landscape("lower", lower, price)
        run.zone_lifecycle.extend(tracker_upper.update(asof, upper_regions))
        run.zone_lifecycle.extend(tracker_lower.update(asof, lower_regions))

        lo, hi = float(bar["low"]), float(bar["high"])
        for m in members:
            if candle_touches_pool(lo, hi, float(m["lower_bound"]), float(m["upper_bound"])):
                ev = "LOWER_ZONE_TOUCHED" if m.get("side") == "lower" else "UPPER_ZONE_TOUCHED"
                run.confirmations.append({"asof_utc": asof, "event": ev, "pool_id": m["pool_id"], "price": price})

        states = landscape_states(upper, lower, price, rebuild)
        run.landscape_states.append({"asof_utc": asof, "states": "|".join(states), "regime": regime})

        umax = upper["canonical_gaps"]["LANDSCAPE_MAX_GAP"]
        lmax = lower["canonical_gaps"]["LANDSCAPE_MAX_GAP"]
        metrics_row = {
            "asof_utc": asof,
            "pool_decision_close": _iso_z(dc),
            "price": price,
            "upper_pool_count": upper["active_original_id_count"],
            "lower_pool_count": lower["active_original_id_count"],
            "upper_logical_origins": upper["active_logical_origin_count"],
            "lower_logical_origins": lower["active_logical_origin_count"],
            "upper_landscape_max_gap": umax["gap_width"] if umax else 0.0,
            "lower_landscape_max_gap": lmax["gap_width"] if lmax else 0.0,
            "upper_nearest_gap": (upper["canonical_gaps"]["NEAREST_RELEVANT_GAP"] or {}).get("gap_width"),
            "lower_nearest_gap": (lower["canonical_gaps"]["NEAREST_RELEVANT_GAP"] or {}).get("gap_width"),
            "upper_union": upper["union_coverage_width"],
            "lower_union": lower["union_coverage_width"],
            "upper_max_overlap": upper["max_overlap_depth"],
            "lower_max_overlap": lower["max_overlap_depth"],
            "upper_gap_count": upper["canonical_gaps"]["gap_count"],
            "lower_gap_count": lower["canonical_gaps"]["gap_count"],
        }
        run.metrics_rows.append(metrics_row)

        run.logical_origin_rows.append(
            {
                "asof_utc": asof,
                "new_original_ids": len(new_ids),
                "new_logical_origins": len({origin_logical_v2_key(p) for p in new_ids}),
                "lost_original_ids": len(lost_ids),
                "upper_logical_origins": upper["active_logical_origin_count"],
                "lower_logical_origins": lower["active_logical_origin_count"],
            }
        )

        run.gap_landscape.append(
            {
                "asof_utc": asof,
                "upper": upper["canonical_gaps"],
                "lower": lower["canonical_gaps"],
            }
        )

        ctx = {
            "asof_utc": asof,
            "price": price,
            "regime": regime,
            "publication_event": publication_event,
            "canonical_gaps": {"upper": upper["canonical_gaps"], "lower": lower["canonical_gaps"]},
            "display_top5_gaps_preview": {
                "upper": (upper.get("gaps") or [])[:5],
                "lower": (lower.get("gaps") or [])[:5],
                "note": "DISPLAY_ONLY not LANDSCAPE_MAX",
            },
            "upper_landscape": {
                "pool_count": upper["active_original_id_count"],
                "logical_origins": upper["active_logical_origin_count"],
                "clusters": len(upper.get("clusters") or []),
                "union": upper["union_coverage_width"],
                "bands": upper.get("bands"),
            },
            "lower_landscape": {
                "pool_count": lower["active_original_id_count"],
                "logical_origins": lower["active_logical_origin_count"],
                "clusters": len(lower.get("clusters") or []),
                "union": lower["union_coverage_width"],
                "bands": lower.get("bands"),
            },
            "target_zones_upper": [r["zone_id"] for r in upper_regions],
            "target_zones_lower": [r["zone_id"] for r in lower_regions],
            "rolling": rebuild,
            "states": states,
        }
        run.contexts.append(ctx)

        i0 = max(0, i - 12)
        recent = [float(bars5_map[grid[k]]["close"]) for k in range(i0, i + 1)]
        swing = "up" if len(recent) > 1 and recent[-1] > recent[0] else "down" if len(recent) > 1 else "flat"
        run.baseline.append(
            {
                "asof_utc": asof,
                "price": price,
                "ema9": ema.get("ema9"),
                "ema20": ema.get("ema20"),
                "ema59": ema.get("ema59"),
                "ema200": ema.get("ema200"),
                "dist_ema200_pct": ((price - ema["ema200"]) / ema["ema200"] * 100) if ema.get("ema200") else None,
                "trend_1h": swing,
                "regime": regime,
                "ema_ready": ema.get("ema200") is not None,
            }
        )

    for zid, z in {**tracker_upper.zones, **tracker_lower.zones}.items():
        run.tracked_zones.append(z)
    return run


def regression_tests(run: BigPictureRunV2) -> dict[str, Any]:
    row = next((r for r in run.metrics_rows if r["asof_utc"] == REGRESSION_ASOF), None)
    base = next((b for b in run.baseline if b["asof_utc"] == REGRESSION_ASOF), None)
    tests = []
    if row:
        tests.append(
            {
                "name": "gap_lower_landscape_max_regression",
                "pass": abs(float(row["lower_landscape_max_gap"]) - REGRESSION_LOWER_GAP) < 1e-9,
                "expected": REGRESSION_LOWER_GAP,
                "actual": row["lower_landscape_max_gap"],
            }
        )
        tests.append(
            {
                "name": "gap_upper_landscape_max_regression",
                "pass": abs(float(row["upper_landscape_max_gap"]) - REGRESSION_UPPER_GAP) < 1e-9,
                "expected": REGRESSION_UPPER_GAP,
                "actual": row["upper_landscape_max_gap"],
            }
        )
        ctx = next(c for c in run.contexts if c["asof_utc"] == REGRESSION_ASOF)
        lcg = ctx["canonical_gaps"]["lower"]["LANDSCAPE_MAX_GAP"]["gap_width"]
        tests.append(
            {
                "name": "context_metrics_gap_parity_lower",
                "pass": abs(float(lcg) - float(row["lower_landscape_max_gap"])) < 1e-12,
            }
        )
    if base:
        tests.append({"name": "ema200_ready_at_window_start", "pass": bool(base.get("ema_ready"))})
    mism = 0
    for c in run.contexts:
        for side in ("upper", "lower"):
            cg = c["canonical_gaps"][side]["LANDSCAPE_MAX_GAP"]
            m = next(r for r in run.metrics_rows if r["asof_utc"] == c["asof_utc"])
            field = f"{side}_landscape_max_gap" if side == "lower" else f"{side}_landscape_max_gap"
            if side == "upper":
                field = "upper_landscape_max_gap"
            else:
                field = "lower_landscape_max_gap"
            if cg and abs(cg["gap_width"] - float(m[field])) > 1e-12:
                mism += 1
    tests.append({"name": "all_asof_gap_parity", "pass": mism == 0, "mismatch_count": mism})
    tests.append(
        {
            "name": "logical_origins_above_two_at_start",
            "pass": row is not None and int(row["lower_logical_origins"]) > 2,
            "lower_logical_origins": row.get("lower_logical_origins") if row else None,
        }
    )
    return {"tests": tests, "pass": all(t["pass"] for t in tests)}
