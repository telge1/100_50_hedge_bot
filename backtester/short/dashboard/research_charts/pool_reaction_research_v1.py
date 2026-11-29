"""Upper-pool touch events, reaction outcomes, threshold grid (research only)."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from research_charts.historical_lmv2_backtester_adapter_v1 import canonical_active_member
from research_charts.historical_lmv2_frozen_short_signal_v1 import (
    _iso_z,
    _utc,
    decision_close_grid,
    parse_decision_close,
)
from research_charts.historical_pool_state_v1 import load_historical_pool_state_at_close
from research_charts.liquidity_context_engine_v1 import (
    candle_touches_pool,
    compute_ema_history,
    merge_interval_clusters,
)


def _subtype(pid: str) -> str:
    if ":micro:" in pid:
        return "micro"
    if ":normal:" in pid:
        return "normal"
    return "other"
from research_charts.liquidity_lower_depletion_audit_v1 import union_intervals

RESEARCH_VERSION = "pool_reaction_research_v1"
SYMBOL = "DOGEUSDT"
PD = 10
HORIZONS_MIN = (15, 30, 60, 120)
TARGET_PCTS = (0.20, 0.35, 0.50, 0.75, 1.00)
MIN_RANK_SAMPLE = 25
PRICE_WINDOW_PCT = 3.0

STRENGTH_THRESHOLDS = (0.0, 2.0, 4.0, 6.0)
AGE_THRESHOLDS_MIN = (0, 60, 240, 720)
GAP_THRESHOLDS_PCT = (0.5, 1.0, 1.5, 2.0)
TOUCH_MODES = ("first_touch", "repeat_touch", "all")


def optimizer_parameter_space() -> dict[str, Any]:
    return {
        "version": RESEARCH_VERSION,
        "symbol": SYMBOL,
        "pool_detail": PD,
        "horizons_min": list(HORIZONS_MIN),
        "target_pcts": list(TARGET_PCTS),
        "strength_min": list(STRENGTH_THRESHOLDS),
        "pool_age_min_minutes": list(AGE_THRESHOLDS_MIN),
        "gap_to_lower_min_pct": list(GAP_THRESHOLDS_PCT),
        "touch_modes": list(TOUCH_MODES),
        "min_rank_sample": MIN_RANK_SAMPLE,
        "exploratory_in_sample": True,
    }


def config_hash() -> str:
    return hashlib.sha256(json.dumps(optimizer_parameter_space(), sort_keys=True).encode()).hexdigest()


def event_id(pool_id: str, touch_open_iso: str) -> str:
    return hashlib.sha256(f"{pool_id}|{touch_open_iso}".encode()).hexdigest()[:32]


class PoolSnapshotCache:
    def __init__(self, client, database: str, pd: int = PD) -> None:
        self.client = client
        self.database = database
        self.pd = pd
        self._cache: dict[str, dict[str, dict]] = {}

    def at_close(self, dc: datetime) -> dict[str, dict]:
        key = _iso_z(dc)
        if key not in self._cache:
            st = load_historical_pool_state_at_close(
                dc, pool_detail=self.pd, client=self.client, database=self.database, include_remaining=False
            )
            m: dict[str, dict] = {}
            for row in st.active_members:
                c = canonical_active_member(row)
                m[str(c["pool_id"])] = {
                    "pool_id": c["pool_id"],
                    "side": c.get("side"),
                    "bottom": float(c["lower_bound"]),
                    "top": float(c["upper_bound"]),
                    "strength": float(c["strength"]) if c.get("strength") is not None else None,
                    "strength_class": c.get("strength_class"),
                    "known_at": c.get("known_at"),
                }
            self._cache[key] = m
        return self._cache[key]


def _latest_decision_close(candle_open: datetime, grid: list[datetime]) -> datetime | None:
    co = _utc(candle_open)
    best = None
    for dc in grid:
        if dc <= co:
            best = dc
        else:
            break
    return best


def _known_before(pool: dict, candle_open: datetime) -> bool:
    ka = pool.get("known_at")
    if not ka:
        return False
    return parse_decision_close(ka) < _utc(candle_open)


def _pool_width_pct(bottom: float, top: float) -> float:
    mid = (bottom + top) / 2.0
    return (top - bottom) / mid * 100.0 if mid else 0.0


def _gap_to_nearest_lower(uppers_pool: dict, lowers: list[dict]) -> float | None:
    """Free space % from upper bottom down to nearest lower top below."""
    ub = float(uppers_pool["bottom"])
    candidates = [float(p["top"]) for p in lowers if p.get("side") == "lower" and float(p["top"]) < ub]
    if not candidates:
        return None
    nearest_top = max(candidates)
    return (ub - nearest_top) / ub * 100.0 if ub else None


def _zone_counts(members: dict[str, dict], ref_price: float) -> tuple[int, int]:
    lo = ref_price * (1.0 - PRICE_WINDOW_PCT / 100.0)
    hi = ref_price * (1.0 + PRICE_WINDOW_PCT / 100.0)
    ups = [v for v in members.values() if v.get("side") == "upper" and v["bottom"] <= hi and v["top"] >= lo]
    lows = [v for v in members.values() if v.get("side") == "lower" and v["bottom"] <= hi and v["top"] >= lo]
    uc = len(merge_interval_clusters(ups, dedupe_micro_normal=True))
    lc = len(merge_interval_clusters(lows, dedupe_micro_normal=True))
    return uc, lc


def _ema_at_time(bars15: list[dict], t: datetime) -> dict[str, Any]:
    closed = [b for b in bars15 if _utc(b["close_time"]) <= t]
    hist = compute_ema_history(closed)
    if not hist:
        return {"mom_NOT_VERIFIED": True}
    return hist[-1]


def detect_touch_events(
    *,
    window_start: datetime,
    window_end: datetime,
    m1: dict[datetime, dict],
    grid: list[datetime],
    pool_cache: PoolSnapshotCache,
    prior_touch_counts: dict[str, int],
    bars15: list[dict],
) -> tuple[list[dict], list[dict], dict[str, int], list[dict]]:
    """Return (events, touch_audit_rows, updated_touch_counts, cluster_events)."""
    events: list[dict] = []
    audit: list[dict] = []
    cluster_events: list[dict] = []
    in_touch: dict[str, bool] = {}
    already_at_open: dict[str, bool] = {}
    counts = dict(prior_touch_counts)

    minutes = sorted(t for t in m1 if window_start <= t < window_end)
    prev_members: dict[str, dict] | None = None
    last_dc: datetime | None = None

    for i, t_open in enumerate(minutes):
        dc = _latest_decision_close(t_open, grid)
        if dc is None:
            continue
        if dc != last_dc:
            members = pool_cache.at_close(dc)
            last_dc = dc
        else:
            members = prev_members or pool_cache.at_close(dc)
        prev_members = members

        c = m1[t_open]
        low, high, close = float(c["low"]), float(c["high"]), float(c["close"])
        uppers = [p for p in members.values() if p.get("side") == "upper"]

        for p in uppers:
            pid = str(p["pool_id"])
            if not _known_before(p, t_open):
                continue
            b, top = float(p["bottom"]), float(p["top"])
            touching = candle_touches_pool(low, high, b, top)
            was = in_touch.get(pid, False)

            if i > 0:
                prev_t = minutes[i - 1]
                pc = m1[prev_t]
                prev_touch = candle_touches_pool(float(pc["low"]), float(pc["high"]), b, top)
            else:
                prev_touch = False

            if touching and not prev_touch:
                open_p = float(c["open"])
                intersect_flag = "ALREADY_INTERSECTING" if b <= open_p <= top else "FRESH_ENTRY"
                prior = counts.get(pid, 0)
                touch_kind = "first_touch" if prior == 0 else "repeat_touch"
                if window_start <= t_open < window_end:
                    ka = p.get("known_at")
                    known_dt = parse_decision_close(ka) if ka else None
                    age_min = (t_open - known_dt).total_seconds() / 60.0 if known_dt else None
                    active_dur_min = age_min
                    lowers = [v for v in members.values() if v.get("side") == "lower"]
                    gap = _gap_to_nearest_lower(p, lowers)
                    uc, lc = _zone_counts(members, close)
                    ema = _ema_at_time(bars15, t_open)
                    eid = event_id(pid, _iso_z(t_open))
                    ev = {
                        "event_id": eid,
                        "pool_id": pid,
                        "pd": PD,
                        "side": "upper",
                        "subtype": _subtype(pid),
                        "bottom": b,
                        "top": top,
                        "strength": p.get("strength"),
                        "strength_class": p.get("strength_class"),
                        "known_at": ka,
                        "touch_open_utc": _iso_z(t_open),
                        "decision_close_asof": _iso_z(dc),
                        "touch_intersect_flag": intersect_flag,
                        "touch_kind": touch_kind,
                        "prior_touch_count": prior,
                        "pool_age_minutes": age_min,
                        "active_duration_minutes": active_dur_min,
                        "pool_width_pct": _pool_width_pct(b, top),
                        "gap_to_nearest_lower_pct": gap,
                        "upper_zones_in_window": uc,
                        "lower_zones_in_window": lc,
                        "ref_price": close,
                        "mom_ema9": ema.get("ema9"),
                        "mom_ema20": ema.get("ema20"),
                        "mom_ema9_slope": ema.get("ema9_slope"),
                        "mom_ema9_ema20_spread": ema.get("ema9_ema20_spread"),
                    }
                    events.append(ev)
                    audit.append({**ev, "audit": "touch_start"})
                    counts[pid] = prior + 1

                    cluster = merge_interval_clusters(
                        [
                            {
                                "pool_id": x["pool_id"],
                                "bottom": x["bottom"],
                                "top": x["top"],
                            }
                            for x in uppers
                            if candle_touches_pool(low, high, float(x["bottom"]), float(x["top"]))
                            and _known_before(x, t_open)
                        ],
                        dedupe_micro_normal=True,
                    )
                    if cluster:
                        cluster_events.append(
                            {
                                "event_id": eid + "_cl",
                                "source_event_id": eid,
                                "touch_open_utc": _iso_z(t_open),
                                "cluster_count": len(cluster),
                                "pool_ids": "|".join(sorted({pid for cl in cluster for pid in cl["pool_ids"]})),
                            }
                        )

            in_touch[pid] = touching

    return events, audit, counts, cluster_events


def measure_reaction(
    m1: dict[datetime, dict],
    touch_open: datetime,
    ref_price: float,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "ref_price": ref_price,
        "touch_open_utc": _iso_z(touch_open),
    }
    ambiguous = 0
    for h in HORIZONS_MIN:
        end = touch_open + timedelta(minutes=h)
        path = sorted(t for t in m1 if touch_open < t <= end)
        if not path:
            row[f"outcome_{h}m_NOT_VERIFIED"] = True
            continue
        lows = [float(m1[t]["low"]) for t in path]
        highs = [float(m1[t]["high"]) for t in path]
        mfe_pct = (ref_price - min(lows)) / ref_price * 100.0
        mae_pct = (max(highs) - ref_price) / ref_price * 100.0
        row[f"mfe_pct_{h}m"] = mfe_pct
        row[f"mae_pct_{h}m"] = mae_pct
        first_target = None
        first_adverse = None
        verdict = "UNRESOLVED"
        for t in path:
            lo, hi = float(m1[t]["low"]), float(m1[t]["high"])
            for tgt in TARGET_PCTS:
                hit = lo <= ref_price * (1.0 - tgt / 100.0)
                adv = hi >= ref_price * (1.0 + tgt / 100.0)
                if hit and adv:
                    ambiguous += 1
                    verdict = "AMBIGUOUS"
                    break
                if hit and first_target is None:
                    first_target = (tgt, _iso_z(t))
                if adv and first_adverse is None:
                    first_adverse = (tgt, _iso_z(t))
            if verdict == "AMBIGUOUS":
                break
        if verdict != "AMBIGUOUS":
            if first_target and (not first_adverse or first_target[1] <= first_adverse[1]):
                verdict = "REBOUND"
            elif first_adverse and (not first_target or first_adverse[1] < first_target[1]):
                verdict = "BREAKOUT"
            elif first_target:
                verdict = "REBOUND"
            elif first_adverse:
                verdict = "BREAKOUT"
        row[f"verdict_{h}m"] = verdict
        row[f"first_target_{h}m"] = first_target[0] if first_target else None
        row[f"first_adverse_{h}m"] = first_adverse[0] if first_adverse else None
    row["ambiguous_bar_count"] = ambiguous
    return row


def _wilson_ci(successes: int, n: int, z: float = 1.96) -> tuple[float | None, float | None]:
    if n <= 0:
        return None, None
    p = successes / n
    denom = 1 + z**2 / n
    center = (p + z**2 / (2 * n)) / denom
    margin = z * math.sqrt((p * (1 - p) + z**2 / (4 * n)) / n) / denom
    return center - margin, center + margin


def threshold_sweep(rows: list[dict]) -> list[dict]:
    """rows: merged event + outcome at 60m primary."""
    baseline_n = len(rows)
    base_rebound = sum(1 for r in rows if r.get("verdict_60m") == "REBOUND") / baseline_n if baseline_n else 0
    out: list[dict] = []
    for smin in STRENGTH_THRESHOLDS:
        for amin in AGE_THRESHOLDS_MIN:
            for gmin in GAP_THRESHOLDS_PCT:
                for mode in TOUCH_MODES:
                    sub = []
                    for r in rows:
                        st = r.get("strength")
                        if st is None or float(st) < smin:
                            continue
                        age = r.get("pool_age_minutes")
                        if age is None or float(age) < amin:
                            continue
                        gap = r.get("gap_to_nearest_lower_pct")
                        if gap is None or float(gap) < gmin:
                            continue
                        tk = r.get("touch_kind")
                        if mode == "first_touch" and tk != "first_touch":
                            continue
                        if mode == "repeat_touch" and tk != "repeat_touch":
                            continue
                        sub.append(r)
                    n = len(sub)
                    reb = sum(1 for r in sub if r.get("verdict_60m") == "REBOUND")
                    brk = sum(1 for r in sub if r.get("verdict_60m") == "BREAKOUT")
                    amb = sum(1 for r in sub if r.get("verdict_60m") == "AMBIGUOUS")
                    unr = n - reb - brk - amb
                    ci_lo, ci_hi = _wilson_ci(reb, n)
                    mfe_vals = [float(r["mfe_pct_60m"]) for r in sub if r.get("mfe_pct_60m") not in (None, "")]
                    mae_vals = [float(r["mae_pct_60m"]) for r in sub if r.get("mae_pct_60m") not in (None, "")]
                    mfe_med = statistics.median(mfe_vals) if mfe_vals else None
                    mae_med = statistics.median(mae_vals) if mae_vals else None
                    out.append(
                        {
                            "strength_min": smin,
                            "age_min_minutes": amin,
                            "gap_min_pct": gmin,
                            "touch_mode": mode,
                            "event_count": n,
                            "rebound_count": reb,
                            "breakout_count": brk,
                            "ambiguous_count": amb,
                            "unresolved_count": unr,
                            "rebound_rate": reb / n if n else None,
                            "breakout_rate": brk / n if n else None,
                            "rebound_rate_vs_baseline": (reb / n - base_rebound) if n else None,
                            "wilson_ci_lo": ci_lo,
                            "wilson_ci_hi": ci_hi,
                            "rankable": n >= MIN_RANK_SAMPLE,
                            "median_mfe_60m_pct": mfe_med,
                            "median_mae_60m_pct": mae_med,
                        }
                    )
    return out


def robustness_periods(rows: list[dict]) -> list[dict]:
    periods = (
        ("2026-06-01", "2026-06-09"),
        ("2026-06-10", "2026-06-18"),
        ("2026-06-19", "2026-06-28"),
    )
    out = []
    for name, (a, b) in zip(("jun_01_09", "jun_10_18", "jun_19_27"), periods):
        sa, sb = parse_decision_close(a + "T00:00:00Z"), parse_decision_close(b + "T00:00:00Z")
        sub = [r for r in rows if sa <= parse_decision_close(r["touch_open_utc"]) < sb]
        n = len(sub)
        reb = sum(1 for r in sub if r.get("verdict_60m") == "REBOUND")
        out.append(
            {
                "period": name,
                "event_count": n,
                "rebound_rate_60m": reb / n if n else None,
                "ambiguous_rate_60m": sum(1 for r in sub if r.get("verdict_60m") == "AMBIGUOUS") / n if n else None,
            }
        )
    return out


def audit_sample(rows: list[dict], n: int = 5) -> dict[str, Any]:
    import random

    random.seed(42)
    pick = random.sample(rows, min(n, len(rows))) if rows else []
    issues = []
    for r in pick:
        if r.get("strength") is None:
            issues.append({"event_id": r["event_id"], "issue": "MISSING_STRENGTH"})
        if r.get("verdict_60m") == "AMBIGUOUS":
            issues.append({"event_id": r["event_id"], "issue": "AMBIGUOUS_60m"})
    return {"sample_size": len(pick), "sample_ids": [r["event_id"] for r in pick], "issues": issues, "pass": len(issues) == 0}
