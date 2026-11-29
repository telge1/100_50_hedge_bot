"""Phase 6XR — secondary audit of Phase 6X landscape outputs (read-only)."""

from __future__ import annotations

import gzip
import json
import math
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Iterator

AUDIT_VERSION = "landscape_results_audit_v1"

# Fixed geometric class rules (documented; not tuned on outcome labels).
DENSITY_PRODUCT = "union_width * max_overlap_depth per side"
THIN_QUANTILE = 0.25
DENSE_QUANTILE = 0.75
DIST_MATCH_MAX_DELTA_PCT = 0.5
DIST_MATCH_MAX_SIDE_PCT = 2.0
EPISODE_GAP_HOURS = 6


def iter_jsonl_gz(path: Path) -> Iterator[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def list_day_files(root: Path) -> list[Path]:
    return sorted(root.glob("*.jsonl.gz"))


def side_density(union_width: float, max_overlap: float) -> float:
    return float(union_width or 0) * float(max_overlap or 0)


def compute_density_quantiles(rows: list[dict]) -> dict[str, float]:
    du = sorted(side_density(r.get("upper_union_width"), r.get("upper_max_overlap")) for r in rows)
    dl = sorted(side_density(r.get("lower_union_width"), r.get("lower_max_overlap")) for r in rows)
    n = len(rows)

    def q(vals: list[float], p: float) -> float:
        if not vals:
            return 0.0
        i = min(n - 1, max(0, int(p * (n - 1))))
        return vals[i]

    return {
        "upper_p25": q(du, THIN_QUANTILE),
        "upper_p75": q(du, DENSE_QUANTILE),
        "lower_p25": q(dl, THIN_QUANTILE),
        "lower_p75": q(dl, DENSE_QUANTILE),
        "n": n,
    }


def classify_imbalance(row: dict, q: dict[str, float]) -> str:
    du = side_density(row.get("upper_union_width"), row.get("upper_max_overlap"))
    dl = side_density(row.get("lower_union_width"), row.get("lower_max_overlap"))
    u_thin, u_dense = du <= q["upper_p25"], du >= q["upper_p75"]
    l_thin, l_dense = dl <= q["lower_p25"], dl >= q["lower_p75"]
    if l_dense and u_thin:
        return "A_lower_dense_upper_thin"
    if u_dense and l_thin:
        return "B_upper_dense_lower_thin"
    if u_dense and l_dense:
        return "C_both_dense"
    if u_thin and l_thin:
        return "D_both_thin"
    return "E_unclassified"


def wilson_ci(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def outcome_side_label(first_side: str | None) -> str:
    if not first_side:
        return "unknown"
    fs = str(first_side).lower()
    if fs == "upper":
        return "upper"
    if fs == "lower":
        return "lower"
    if fs == "neither":
        return "neither"
    if "ambiguous" in fs:
        return "ambiguous"
    return fs


def episode_key(decision_close: str, imbalance: str) -> str:
    dt = datetime.fromisoformat(decision_close.replace("Z", "+00:00"))
    bucket = int(dt.timestamp() // (EPISODE_GAP_HOURS * 3600))
    return f"{imbalance}|{bucket}"


def load_all_outcomes(out_dir: Path) -> list[dict]:
    rows = []
    for p in list_day_files(out_dir / "outcomes_separate"):
        rows.extend(iter_jsonl_gz(p))
    return rows


def reproduce_outcome_counts(rows: list[dict]) -> dict[str, Any]:
    c = Counter(outcome_side_label(r.get("first_side")) for r in rows)
    return {
        "n_outcomes": len(rows),
        "upper_first": c.get("upper", 0),
        "lower_first": c.get("lower", 0),
        "neither": c.get("neither", 0),
        "ambiguous": c.get("ambiguous", 0),
    }


def outcome_contract(rows: list[dict]) -> dict[str, Any]:
    sample = rows[0] if rows else {}
    return {
        "horizon_min": sample.get("horizon_min"),
        "pd": sample.get("pd"),
        "upper_target_definition": "nearest upper cluster bottom (primary_upper_bottom proxy from locked_features / upper_nearest_dist)",
        "lower_target_definition": "nearest lower cluster top (primary_lower_top proxy)",
        "code_reference": "phase6x: ut=snap['upper']['nearest_cluster']; up_tgt=ut['bottom']; lo_tgt=lt['top']",
        "user_vision_mismatch": (
            "Targets are NEAREST geometric clusters, not the broadest/densest pool concentration. "
            "Do not interpret first-passage as test of dense-liquidity attraction."
        ),
        "target_definition_mismatch": True,
        "intrabar_ambiguity": "first_side ambiguous when both hit same 1m bar timestamp ordering",
        "overlap_ids": "not deduplicated in outcome; multiple pool IDs may map to same nearest cluster edge",
    }


def h1_results(rows: list[dict], q: dict[str, float]) -> tuple[list[dict], dict[str, Any]]:
    detail_rows = []
    by_class: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        imb = classify_imbalance(r, q)
        r2 = {**r, "imbalance_class": imb}
        by_class[imb].append(r2)
        detail_rows.append(
            {
                "decision_close": r["decision_close"],
                "imbalance_class": imb,
                "first_side": r.get("first_side"),
                "upper_nearest_dist_pct": r.get("upper_nearest_dist_pct"),
                "lower_nearest_dist_pct": r.get("lower_nearest_dist_pct"),
                "upper_density": side_density(r.get("upper_union_width"), r.get("upper_max_overlap")),
                "lower_density": side_density(r.get("lower_union_width"), r.get("lower_max_overlap")),
            }
        )
    summary = {}
    for cls, grp in by_class.items():
        n = len(grp)
        ep_seen: set[str] = set()
        for r in grp:
            ep_seen.add(episode_key(r["decision_close"], cls))
        c = Counter(outcome_side_label(r.get("first_side")) for r in grp)
        u, l = c.get("upper", 0), c.get("lower", 0)
        summary[cls] = {
            "snapshots": n,
            "episodes": len(ep_seen),
            "upper_first": u,
            "lower_first": l,
            "neither": c.get("neither", 0),
            "ambiguous": c.get("ambiguous", 0),
            "upper_first_rate": u / n if n else None,
            "upper_first_ci95": wilson_ci(u, n),
        }
    dist_ctrl = []
    for r in rows:
        ud = float(r.get("upper_nearest_dist_pct") or 99)
        ld = float(r.get("lower_nearest_dist_pct") or 99)
        if abs(ud - ld) <= DIST_MATCH_MAX_DELTA_PCT and ud <= DIST_MATCH_MAX_SIDE_PCT and ld <= DIST_MATCH_MAX_SIDE_PCT:
            dist_ctrl.append(r)
    dc = Counter(outcome_side_label(r.get("first_side")) for r in dist_ctrl)
    summary["distance_controlled"] = {
        "snapshots": len(dist_ctrl),
        "upper_first": dc.get("upper", 0),
        "lower_first": dc.get("lower", 0),
        "criteria_pct": f"|Δdist|<={DIST_MATCH_MAX_DELTA_PCT} and both<={DIST_MATCH_MAX_SIDE_PCT}%",
    }
    return detail_rows, {"classes": summary, "quantiles": q, "density_rule": DENSITY_PRODUCT}


def h1_hypothesis_test(summary: dict) -> str:
    """Descriptive: does denser side get hit first more often within comparable classes?"""
    classes = summary.get("classes", {})
    a = classes.get("A_lower_dense_upper_thin", {})
    b = classes.get("B_upper_dense_lower_thin", {})
    if not a.get("snapshots") or not b.get("snapshots"):
        return "NOT_EVALUABLE"
    # In A expect lower_first > upper_first; in B opposite
    a_lower_rate = a.get("lower_first", 0) / a["snapshots"]
    b_upper_rate = b.get("upper_first", 0) / b["snapshots"]
    margin = 0.05
    ok_a = a_lower_rate >= a.get("upper_first_rate", 0) + margin
    ok_b = b_upper_rate >= (b.get("lower_first", 0) / b["snapshots"]) + margin
    return "DESCRIPTIVE_SUPPORT" if ok_a and ok_b else "INCONCLUSIVE"


def month_key(dc: str) -> str:
    return dc[:7]


def monthly_breakdown(rows: list[dict], q: dict[str, float]) -> list[dict]:
    out = []
    by_m: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_m[month_key(r["decision_close"])].append(r)
    for m in sorted(by_m):
        rep = reproduce_outcome_counts(by_m[m])
        imb = Counter(classify_imbalance(r, q) for r in by_m[m])
        out.append({"month": m, **rep, "imbalance_counts": dict(imb)})
    return out


def episode_audit(rows: list[dict], q: dict[str, float]) -> dict[str, Any]:
    episodes: dict[str, dict] = {}
    for r in rows:
        imb = classify_imbalance(r, q)
        ek = episode_key(r["decision_close"], imb)
        if ek not in episodes:
            episodes[ek] = {"first": r["decision_close"], "imbalance": imb, "count": 0}
        episodes[ek]["count"] += 1
    counts = [e["count"] for e in episodes.values()]
    return {
        "episode_definition": f"{EPISODE_GAP_HOURS}h bucket x imbalance_class, first timestamp kept for rates",
        "n_snapshots": len(rows),
        "n_episodes": len(episodes),
        "mean_snapshots_per_episode": statistics.mean(counts) if counts else 0,
        "max_snapshots_per_episode": max(counts) if counts else 0,
        "pct_snapshots_in_multi_bar_episodes": sum(1 for c in counts if c > 1) / len(counts) if counts else 0,
    }


def scan_consolidation(out_dir: Path) -> list[dict]:
    rows = []
    for p in list_day_files(out_dir / "consolidation_events"):
        rows.extend(iter_jsonl_gz(p))
    return rows


def scan_birth_death(out_dir: Path) -> list[dict]:
    rows = []
    for p in list_day_files(out_dir / "pool_birth_death"):
        for row in iter_jsonl_gz(p):
            if row.get("pd") == 10:
                rows.append(row)
    return rows


def scan_bridges(out_dir: Path) -> list[dict]:
    rows = []
    for p in list_day_files(out_dir / "bridge_pool_events"):
        for row in iter_jsonl_gz(p):
            if row.get("pd") == 10:
                rows.append(row)
    return rows


def scan_gaps_pd10(out_dir: Path, max_days: int | None = None) -> list[dict]:
    rows = []
    files = list_day_files(out_dir / "gap_catalog")
    if max_days:
        files = files[:max_days]
    for p in files:
        for row in iter_jsonl_gz(p):
            if row.get("pd") == 10:
                rows.append(row)
    return rows


def h3_post_cluster(rows: list[dict], cons: list[dict]) -> list[dict]:
    """Hit concentration then consolidation within 8h (descriptive; limited linkage)."""
    cons_times = sorted(
        datetime.fromisoformat(c["decision_close"].replace("Z", "+00:00")) for c in cons
    )
    out = []
    for r in rows:
        if not r.get("hit_upper_utc") and not r.get("hit_lower_utc"):
            continue
        dc = datetime.fromisoformat(r["decision_close"].replace("Z", "+00:00"))
        hit_t = r.get("hit_upper_utc") or r.get("hit_lower_utc")
        if not hit_t:
            continue
        ht = datetime.fromisoformat(hit_t.replace("Z", "+00:00"))
        cons_after = [t for t in cons_times if ht < t <= ht + timedelta(hours=8)]
        out.append(
            {
                "decision_close": r["decision_close"],
                "first_side": r.get("first_side"),
                "hit_utc": hit_t,
                "consolidation_within_8h": len(cons_after) > 0,
                "consolidation_count_8h": len(cons_after),
            }
        )
    return out


def h4_rebuild(cons: list[dict], births: list[dict]) -> list[dict]:
    birth_by_dc = {b["decision_close"]: b for b in births}
    out = []
    for c in cons:
        dc = c["decision_close"]
        b = birth_by_dc.get(dc, {})
        nu = len(b.get("new_upper") or [])
        nl = len(b.get("new_lower") or [])
        if nu > nl * 1.5 and nu >= 2:
            cls = "UPPER_REBUILD_DOMINANT"
        elif nl > nu * 1.5 and nl >= 2:
            cls = "LOWER_REBUILD_DOMINANT"
        elif nu == 0 and nl == 0:
            cls = "THIN_BOTH"
        elif abs(nu - nl) <= 1:
            cls = "BALANCED"
        else:
            cls = "UNCLASSIFIED"
        out.append(
            {
                "decision_close": dc,
                "new_upper": nu,
                "new_lower": nl,
                "rebuild_class": cls,
                "range_pct": c.get("range_pct"),
            }
        )
    return out


def h5_bridge_lead_lag(bridges: list[dict], rows: list[dict]) -> list[dict]:
    """Coarse: bridge event time vs next regime change in outcomes (same day proxy)."""
    regime_by_dc = {r["decision_close"]: r.get("regime") for r in rows}
    sorted_dcs = sorted(regime_by_dc.keys())
    out = []
    for b in bridges:
        dc = b["decision_close"]
        idx = sorted_dcs.index(dc) if dc in sorted_dcs else -1
        next_reg = None
        for j in range(idx + 1, min(idx + 16, len(sorted_dcs))):
            if regime_by_dc[sorted_dcs[j]] != regime_by_dc.get(dc):
                next_reg = sorted_dcs[j]
                break
        out.append(
            {
                "decision_close": dc,
                "pool_id": b.get("pool_id"),
                "bridge_width": b.get("width"),
                "regime_at_bridge": regime_by_dc.get(dc),
                "next_regime_change_close": next_reg,
                "ordering": "bridge_before_regime_change" if next_reg else "no_regime_change_4h",
            }
        )
    return out


def h6_ema_baseline(rows: list[dict]) -> list[dict]:
    out = []
    by_regime: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_regime[str(r.get("regime"))].append(r)
    for reg, grp in sorted(by_regime.items()):
        c = Counter(outcome_side_label(r.get("first_side")) for r in grp)
        n = len(grp)
        out.append(
            {
                "model": "ema_regime_only",
                "regime": reg,
                "n": n,
                "upper_first": c.get("upper", 0),
                "lower_first": c.get("lower", 0),
                "upper_rate": c.get("upper", 0) / n if n else None,
            }
        )
    c_all = Counter(outcome_side_label(r.get("first_side")) for r in rows)
    n = len(rows)
    out.append(
        {
            "model": "baseline_marginal",
            "regime": "all",
            "n": n,
            "upper_first": c_all.get("upper", 0),
            "lower_first": c_all.get("lower", 0),
            "upper_rate": c_all.get("upper", 0) / n if n else None,
        }
    )
    return out


def pick_examples(rows: list[dict], q: dict[str, float], out_dir: Path, n_support: int = 3, n_counter: int = 3) -> list[dict]:
    """Select documented cases from outcomes + one snapshot line."""
    examples = []
    snap_cache: dict[str, dict] = {}

    def snap(dc: str) -> dict | None:
        if dc in snap_cache:
            return snap_cache[dc]
        day = dc[:10]
        p = out_dir / "full_landscape_snapshots" / f"{day}.jsonl.gz"
        if not p.exists():
            return None
        for row in iter_jsonl_gz(p):
            if row.get("decision_close") == dc and row.get("pd") == 10:
                snap_cache[dc] = row
                return row
        return None

    scored = []
    for r in rows:
        imb = classify_imbalance(r, q)
        fs = outcome_side_label(r.get("first_side"))
        du = side_density(r.get("upper_union_width"), r.get("upper_max_overlap"))
        dl = side_density(r.get("lower_union_width"), r.get("lower_max_overlap"))
        vision_match = (imb == "A_lower_dense_upper_thin" and fs == "lower") or (
            imb == "B_upper_dense_lower_thin" and fs == "upper"
        )
        counter = (imb == "A_lower_dense_upper_thin" and fs == "upper") or (
            imb == "B_upper_dense_lower_thin" and fs == "lower"
        )
        scored.append((vision_match, counter, du + dl, r))
    scored.sort(key=lambda x: (-x[0], -x[2]))
    for r in [x[3] for x in scored if x[0]][:n_support]:
        s = snap(r["decision_close"])
        examples.append(_example_row(r, s, "vision_support"))
    scored.sort(key=lambda x: (-x[1], -x[2]))
    for r in [x[3] for x in scored if x[1]][:n_counter]:
        s = snap(r["decision_close"])
        examples.append(_example_row(r, s, "counterexample"))
    return examples


def _example_row(r: dict, s: dict | None, kind: str) -> dict:
    uc = (s or {}).get("upper", {})
    lc = (s or {}).get("lower", {})
    best_u = max(uc.get("clusters") or [], key=lambda c: c.get("pool_count", 0), default={})
    best_l = max(lc.get("clusters") or [], key=lambda c: c.get("pool_count", 0), default={})
    return {
        "kind": kind,
        "decision_close": r["decision_close"],
        "price": r.get("price"),
        "regime": r.get("regime"),
        "imbalance_class": "",
        "first_side_24h": r.get("first_side"),
        "upper_nearest_dist_pct": r.get("upper_nearest_dist_pct"),
        "lower_nearest_dist_pct": r.get("lower_nearest_dist_pct"),
        "densest_upper_pool_count": best_u.get("pool_count"),
        "densest_upper_width": best_u.get("width"),
        "densest_lower_pool_count": best_l.get("pool_count"),
        "densest_lower_width": best_l.get("width"),
        "upper_gaps_count": len(uc.get("gaps") or []),
        "lower_gaps_count": len(lc.get("gaps") or []),
        "outcome_note": "24h first passage to NEAREST cluster edge (see outcome_contract_audit)",
    }


def fix_examples_imbalance(examples: list[dict], rows_map: dict[str, dict], q: dict[str, float]) -> list[dict]:
    for ex in examples:
        r = rows_map.get(ex["decision_close"])
        if r:
            ex["imbalance_class"] = classify_imbalance(r, q)
    return examples
