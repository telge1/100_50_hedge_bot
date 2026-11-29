"""Phase 6S — four-group causal context features (label-free)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any

from research_charts.historical_lmv2_backtester_adapter_v1 import canonical_active_member
from research_charts.historical_lmv2_frozen_short_signal_v1 import (
    _iso_z,
    _utc,
    decision_close_grid,
    parse_decision_close,
)
from research_charts.historical_pool_state_v1 import load_historical_pool_state_at_close
from research_charts.liquidity_context_engine_v1 import compute_ema_history
from research_charts.liquidity_lower_depletion_audit_v1 import (
    classify_touch_inactive,
    coverage_in_band,
    diff_active_sets,
    touch_pool_1m,
)

FEATURE_CONTRACT_VERSION = "phase6s_feature_contract_v1"
PD_PRIMARY = 10
LOWER_BAND_BELOW_PCT = 3.0
UPPER_BAND_ABOVE_PCT = 3.0
LOOKBACK_HOURS = (4, 8, 24)
STRONG_MIN = 4.0
VERY_STRONG_MIN = 6.0

# Fixed forensic band (pilot only — NOT used for cross-trade depletion metrics)
PILOT_FIXED_BAND = (0.08250, 0.08350)
PILOT_FIXED_COVERAGE_CLOSES = (
    "2026-06-10T09:00:00Z",
    "2026-06-10T09:15:00Z",
    "2026-06-10T09:30:00Z",
    "2026-06-10T12:45:00Z",
)
PILOT_FIXED_REF = {
    "2026-06-10T09:00:00Z": 29.5,
    "2026-06-10T09:15:00Z": 25.3,
    "2026-06-10T09:30:00Z": 9.6,
    "2026-06-10T12:45:00Z": 15.5,
}


def feature_contract() -> dict[str, Any]:
    return {
        "version": FEATURE_CONTRACT_VERSION,
        "pd_primary": PD_PRIMARY,
        "lower_depletion": {
            "band_anchor": "signal_close_price",
            "band_lo": f"signal_close * (1 - {LOWER_BAND_BELOW_PCT}/100)",
            "band_hi": "signal_close",
            "tracks_historical_lost_pool_ids": True,
            "lookback_hours": list(LOOKBACK_HOURS),
            "coverage_metric": "union_interval_length / band_width * 100",
        },
        "rebound": {"lookback_hours": list(LOOKBACK_HOURS), "uses_closed_15m_only": True},
        "upper_exposure": {
            "strength_strong": f"{STRONG_MIN} <= strength < {VERY_STRONG_MIN}",
            "strength_very_strong": f"strength >= {VERY_STRONG_MIN}",
            "band_above_pct": UPPER_BAND_ABOVE_PCT,
        },
        "momentum": {"ema_periods": [9, 20], "semantics": "SMA_seed_then_EMA pool_state_maschine.features"},
        "four_groups_only": True,
        "no_ml": True,
        "exploratory_in_sample": True,
    }


class PoolStateCache:
    def __init__(self, client, database: str, pd: int = PD_PRIMARY) -> None:
        self.client = client
        self.database = database
        self.pd = pd
        self._maps: dict[str, dict[str, dict]] = {}

    def members_at(self, dc: datetime) -> dict[str, dict]:
        iso = _iso_z(dc)
        if iso not in self._maps:
            st = load_historical_pool_state_at_close(
                dc, pool_detail=self.pd, client=self.client, database=self.database, include_remaining=False
            )
            m = {}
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
            self._maps[iso] = m
        return self._maps[iso]


def _lowers_in_anchored_band(members: dict[str, dict], band_lo: float, band_hi: float) -> list[dict]:
    return [
        v
        for v in members.values()
        if v.get("side") == "lower" and v["bottom"] <= band_hi and v["top"] >= band_lo
    ]


def _is_strong_upper(p: dict) -> bool:
    sc = str(p.get("strength_class") or "")
    if sc in ("Strong", "Very Strong", "Extreme"):
        return True
    st = p.get("strength")
    if st is not None and float(st) >= STRONG_MIN:
        return True
    return False


def compute_depletion_features(
    cache: PoolStateCache,
    signal_dc: datetime,
    signal_close: float,
    m1: dict[datetime, dict],
) -> dict[str, Any]:
    band_lo = signal_close * (1.0 - LOWER_BAND_BELOW_PCT / 100.0)
    band_hi = signal_close
    start_24 = signal_dc - timedelta(hours=24)
    grid = decision_close_grid(start_24, signal_dc)
    coverages: list[tuple[str, float, int]] = []
    prev_map: dict[str, dict] | None = None
    removed_events: list[dict] = []
    ever_ids: set[str] = set()
    for dc in grid:
        cur = cache.members_at(dc)
        lowers = _lowers_in_anchored_band(cur, band_lo, band_hi)
        cov = coverage_in_band(lowers, band_lo, band_hi)
        coverages.append(( _iso_z(dc), cov["union_coverage_pct_of_band"], cov["active_lower_count"]))
        for pid in cur:
            if cur[pid].get("side") == "lower":
                ever_ids.add(pid)
        if prev_map is not None:
            d = diff_active_sets(prev_map, cur)
            for pid in d["removed"]:
                if prev_map[pid].get("side") != "lower":
                    continue
                b, t = prev_map[pid]["bottom"], prev_map[pid]["top"]
                if t < band_lo or b > band_hi:
                    continue
                touches = touch_pool_1m(m1, b, t, start_24, parse_decision_close(_iso_z(dc)))
                removed_events.append(
                    {
                        "pool_id": pid,
                        "left_active_at": _iso_z(dc),
                        "touched_before_leave": len(touches) > 0,
                        "touch_count": len(touches),
                    }
                )
        prev_map = cur

    pcts = [c[1] for c in coverages]
    peak = max(pcts) if pcts else 0.0
    trough = min(pcts) if pcts else 0.0
    at_signal = pcts[-1] if pcts else 0.0
    at_start = pcts[0] if pcts else 0.0
    peak_idx = pcts.index(peak) if pcts else 0
    peak_time = coverages[peak_idx][0] if coverages else None
    max_drop = 0.0
    drop_time = None
    for i in range(1, len(pcts)):
        drop = pcts[i - 1] - pcts[i]
        if drop > max_drop:
            max_drop = drop
            drop_time = coverages[i][0]
    touched_left = sum(1 for e in removed_events if e["touched_before_leave"])

    def _window_stats(hours: int) -> dict[str, Any]:
        wstart = signal_dc - timedelta(hours=hours)
        wcov = [(iso, pct, n) for iso, pct, n in coverages if parse_decision_close(iso) >= wstart]
        if not wcov:
            return {f"depl_{hours}h_NOT_VERIFIED": True}
        pcts_w = [c[1] for c in wcov]
        at_sig = pcts_w[-1]
        at_wstart = pcts_w[0]
        peak_w = max(pcts_w)
        trough_w = min(pcts_w)
        peak_i = pcts_w.index(peak_w)
        max_drop_w = 0.0
        drop_t = None
        for i in range(1, len(pcts_w)):
            drop = pcts_w[i - 1] - pcts_w[i]
            if drop > max_drop_w:
                max_drop_w = drop
                drop_t = wcov[i][0]
        removed_w = [e for e in removed_events if parse_decision_close(e["left_active_at"]) >= wstart]
        touched_w = sum(1 for e in removed_w if e["touched_before_leave"])
        return {
            f"depl_coverage_at_{hours}h_start_pct": at_wstart,
            f"depl_coverage_at_signal_{hours}h_pct": at_sig,
            f"depl_coverage_max_{hours}h_pct": peak_w,
            f"depl_coverage_min_{hours}h_pct": trough_w,
            f"depl_coverage_change_{hours}h_pct": at_sig - at_wstart,
            f"depl_max_drop_adjacent_{hours}h_pct": max_drop_w,
            f"depl_max_drop_adjacent_{hours}h_time": drop_t,
            f"depl_peak_coverage_{hours}h_time": wcov[peak_i][0],
            f"depl_recovery_from_trough_{hours}h_pct": at_sig - trough_w,
            f"depl_ids_left_active_in_band_{hours}h": len(removed_w),
            f"depl_ids_touched_then_left_active_{hours}h": touched_w,
        }

    out: dict[str, Any] = {
        "depl_band_lo": band_lo,
        "depl_band_hi": band_hi,
        "depl_coverage_at_signal_pct": at_signal,
        "depl_coverage_at_24h_start_pct": at_start,
        "depl_coverage_max_24h_pct": peak,
        "depl_coverage_min_24h_pct": trough,
        "depl_coverage_change_24h_pct": at_signal - at_start,
        "depl_max_drop_from_adjacent_step_pct": max_drop,
        "depl_max_drop_step_time": drop_time,
        "depl_peak_coverage_time": peak_time,
        "depl_recovery_from_trough_pct": at_signal - trough,
        "depl_ids_left_active_in_band_24h": len(removed_events),
        "depl_ids_touched_then_left_active_24h": touched_left,
        "depl_lower_ids_ever_in_window": len(ever_ids),
    }
    for h in LOOKBACK_HOURS:
        out.update(_window_stats(h))
    return out


def compute_rebound_features(bars15: list[dict], signal_dc: datetime, signal_close: float) -> dict[str, Any]:
    out: dict[str, Any] = {}
    bars = [b for b in bars15 if _utc(b["close_time"]) <= signal_dc]
    if not bars:
        return {"rebound_NOT_VERIFIED": True}
    for h in LOOKBACK_HOURS:
        start = signal_dc - timedelta(hours=h)
        win = [b for b in bars if _utc(b["close_time"]) >= start]
        if not win:
            out[f"rebound_{h}h_NOT_VERIFIED"] = True
            continue
        lo = min(float(b["low"]) for b in win)
        lo_bar = min(win, key=lambda b: float(b["low"]))
        lo_time = _iso_z(_utc(lo_bar["close_time"]))
        reb_pct = (signal_close - lo) / lo * 100.0 if lo else None
        out[f"rebound_{h}h_prior_low"] = lo
        out[f"rebound_{h}h_prior_low_time"] = lo_time
        out[f"rebound_{h}h_rebound_pct"] = reb_pct
        out[f"rebound_{h}h_hours_since_low"] = (signal_dc - _utc(lo_bar["close_time"])).total_seconds() / 3600.0
    if len(bars) >= 2:
        out["rebound_last_15m_change_pct"] = (float(bars[-1]["close"]) - float(bars[-2]["close"])) / float(bars[-2]["close"]) * 100
    return out


def compute_upper_features(
    cache: PoolStateCache,
    signal_dc: datetime,
    signal_close: float,
    stop_price: float | None,
    m1: dict[datetime, dict],
    lookback_start: datetime,
) -> dict[str, Any]:
    members = cache.members_at(signal_dc)
    band_hi = signal_close * (1.0 + UPPER_BAND_ABOVE_PCT / 100.0)
    uppers = [
        v
        for v in members.values()
        if v.get("side") == "upper" and v["bottom"] <= band_hi and v["top"] >= signal_close
    ]
    strong = [u for u in uppers if _is_strong_upper(u)]
    between_sl = []
    if stop_price is not None:
        between_sl = [u for u in strong if u["bottom"] <= stop_price and u["top"] >= signal_close]
    above_sl = []
    if stop_price is not None:
        above_sl = [u for u in strong if u["bottom"] > stop_price and u["bottom"] <= band_hi]
    touched = 0
    for u in strong:
        if touch_pool_1m(m1, u["bottom"], u["top"], lookback_start, signal_dc):
            touched += 1
    return {
        "upper_strong_very_count_3pct": len(strong),
        "upper_strong_between_entry_sl_count": len(between_sl),
        "upper_strong_above_sl_within_3pct_count": len(above_sl),
        "upper_strong_with_prior_touch_in_24h": touched,
        "upper_strong_without_prior_touch_in_24h": len(strong) - touched,
        "upper_nearest_strong_dist_pct": (
            min((u["bottom"] - signal_close) / signal_close * 100 for u in strong) if strong else None
        ),
    }


def compute_momentum_features(bars15: list[dict], signal_dc: datetime) -> dict[str, Any]:
    hist = compute_ema_history([b for b in bars15 if _utc(b["close_time"]) <= signal_dc])
    if not hist:
        return {"mom_NOT_VERIFIED": True}
    row = hist[-1]
    return {
        "mom_ema9": row.get("ema9"),
        "mom_ema20": row.get("ema20"),
        "mom_ema9_ema20_spread": row.get("ema9_ema20_spread"),
        "mom_ema9_slope": row.get("ema9_slope"),
        "mom_ema20_slope": row.get("ema20_slope"),
        "mom_bullish_cross_this_bar": row.get("bullish_cross"),
        "mom_last_bullish_cross_close": row.get("last_bullish_cross_close"),
        "mom_last_bearish_cross_close": row.get("last_bearish_cross_close"),
    }


def compute_trade_features(
    *,
    trade_id: str,
    decision_close: str,
    entry_pool_id: str,
    signal_close: float,
    stop_price: float | None,
    cache: PoolStateCache,
    bars15: list[dict],
    m1: dict[datetime, dict],
) -> dict[str, Any]:
    dc = parse_decision_close(decision_close)
    lookback_start = dc - timedelta(hours=24)
    feats: dict[str, Any] = {
        "trade_id": trade_id,
        "decision_close": decision_close,
        "entry_pool_id": entry_pool_id,
        "signal_close": signal_close,
    }
    members = cache.members_at(dc)
    if entry_pool_id not in members:
        feats["SOURCE_IDENTITY"] = "FAIL"
    else:
        feats["SOURCE_IDENTITY"] = "PASS"
    feats.update(compute_depletion_features(cache, dc, signal_close, m1))
    feats.update(compute_rebound_features(bars15, dc, signal_close))
    feats.update(compute_upper_features(cache, dc, signal_close, stop_price, m1, lookback_start))
    feats.update(compute_momentum_features(bars15, dc))
    return feats


def pilot_fixed_band_check(cache: PoolStateCache, signal_close: float) -> dict[str, Any]:
    lo, hi = PILOT_FIXED_BAND
    rows = {}
    for iso in PILOT_FIXED_COVERAGE_CLOSES:
        cov = coverage_in_band(_lowers_in_anchored_band(cache.members_at(parse_decision_close(iso)), lo, hi), lo, hi)
        ref = PILOT_FIXED_REF[iso]
        got = cov["union_coverage_pct_of_band"]
        rows[iso] = {"measured": round(got, 1), "reference_6r2": ref, "match": abs(got - ref) < 0.6}
    return {"fixed_band": PILOT_FIXED_BAND, "checks": rows, "pass": all(v["match"] for v in rows.values())}


def feature_row_hash(row: dict) -> str:
    skip = {"trade_id"}
    body = {k: row[k] for k in sorted(row) if k not in skip}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
