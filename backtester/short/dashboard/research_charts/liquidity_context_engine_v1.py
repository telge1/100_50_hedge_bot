"""Deterministic causal liquidity context reconstruction (research only, no trading)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from research_charts.historical_lmv2_backtester_adapter_v1 import (
    active_members_hash,
    canonical_active_member,
)
from research_charts.historical_lmv2_backtester_input_bridge_v1 import (
    load_historical_lmv2_backtester_input_at_close,
)
from research_charts.historical_lmv2_frozen_short_signal_v1 import (
    _iso_z,
    _utc,
    decision_close_grid,
    parse_decision_close,
)
from research_charts.historical_lmv2_pd_contract_v1 import resolve_historical_pd_config, supported_historical_pool_details
from research_charts.historical_pool_state_v1 import HistoricalPoolStateError, load_historical_pool_state_at_close

ENGINE_VERSION = "liquidity_context_engine_v1"
VISIBILITY = "RESEARCH_HISTORICAL"


def ema_series(closes: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) < period:
        return out
    k = 2.0 / (period + 1)
    value = sum(closes[:period]) / period
    out[period - 1] = value
    for i, price in enumerate(closes[period:], start=period):
        value = price * k + value * (1.0 - k)
        out[i] = float(value)
    return out


def _subtype(pid: str) -> str:
    if ":micro:" in pid:
        return "micro"
    if ":normal:" in pid:
        return "normal"
    return "other"


def intervals_overlap(a_lo: float, a_hi: float, b_lo: float, b_hi: float) -> bool:
    return not (a_hi < b_lo or a_lo > b_hi)


def merge_interval_clusters(
    pools: list[dict],
    *,
    dedupe_micro_normal: bool = True,
) -> list[dict]:
    """Geometric merge of overlapping [bottom, top] intervals; keeps original pool_ids."""
    items = []
    for p in pools:
        b, t = float(p["bottom"]), float(p["top"])
        items.append({"bottom": b, "top": t, "pool_ids": [p["pool_id"]], "pools": [p]})
    items.sort(key=lambda x: (x["bottom"], x["top"]))
    merged: list[dict] = []
    for it in items:
        placed = False
        for m in merged:
            if intervals_overlap(it["bottom"], it["top"], m["bottom"], m["top"]):
                if dedupe_micro_normal:
                    same_band = abs(it["bottom"] - m["bottom"]) < 1e-9 and abs(it["top"] - m["top"]) < 1e-9
                    if same_band:
                        m["pool_ids"].extend(it["pool_ids"])
                        m["pools"].extend(it["pools"])
                        placed = True
                        break
                m["bottom"] = min(m["bottom"], it["bottom"])
                m["top"] = max(m["top"], it["top"])
                m["pool_ids"].extend(it["pool_ids"])
                m["pools"].extend(it["pools"])
                placed = True
                break
        if not placed:
            merged.append(it)
    return merged


def candle_touches_pool(low: float, high: float, bottom: float, top: float) -> bool:
    return low <= top and high >= bottom


@dataclass
class PoolSnapshot:
    pool_id: str
    side: str
    subtype: str
    bottom: float
    top: float
    strength: float | None
    strength_class: str | None
    known_at: str | None
    is_active: bool
    snapshot_id: str
    decision_close: str


def load_active_snapshots(
    closes: list[datetime],
    pd: int,
    *,
    client,
    database: str,
) -> list[PoolSnapshot]:
    rows: list[PoolSnapshot] = []
    hcfg = resolve_historical_pd_config(pd)
    for dc in closes:
        st = load_historical_pool_state_at_close(
            dc,
            pool_detail=pd,
            client=client,
            database=database,
            include_remaining=False,
        )
        dc_iso = _iso_z(dc)
        active_ids = {m["pool_id"] for m in st.active_members}
        for m in st.active_members:
            c = canonical_active_member(m)
            rows.append(
                PoolSnapshot(
                    pool_id=str(c["pool_id"]),
                    side=str(c.get("side") or ""),
                    subtype=_subtype(str(c["pool_id"])),
                    bottom=float(c["lower_bound"]),
                    top=float(c["upper_bound"]),
                    strength=float(c["strength"]) if c.get("strength") is not None else None,
                    strength_class=str(c.get("strength_class") or "") or None,
                    known_at=str(c.get("known_at") or "") or None,
                    is_active=True,
                    snapshot_id=str(st.snapshot_id),
                    decision_close=dc_iso,
                )
            )
    return rows


def derive_state_transitions(snapshots: list[PoolSnapshot]) -> list[dict]:
    """Per pool_id across sorted decision_closes."""
    by_id: dict[str, list[PoolSnapshot]] = {}
    for s in snapshots:
        by_id.setdefault(s.pool_id, []).append(s)
    events: list[dict] = []
    for pid, seq in by_id.items():
        seq.sort(key=lambda x: x.decision_close)
        prev: PoolSnapshot | None = None
        for s in seq:
            if prev is None:
                events.append(
                    {
                        "pool_id": pid,
                        "event": "POOL_BECOMES_ACTIVE",
                        "decision_close": s.decision_close,
                        "known_at": s.known_at,
                    }
                )
                if s.known_at and s.known_at <= s.decision_close:
                    events.append(
                        {
                            "pool_id": pid,
                            "event": "POOL_FIRST_KNOWN",
                            "decision_close": s.decision_close,
                            "known_at": s.known_at,
                        }
                    )
            else:
                if (
                    prev.bottom != s.bottom
                    or prev.top != s.top
                    or prev.strength != s.strength
                    or prev.strength_class != s.strength_class
                ):
                    if prev.bottom != s.bottom or prev.top != s.top:
                        events.append(
                            {
                                "pool_id": pid,
                                "event": "POOL_BOUNDS_CHANGE",
                                "decision_close": s.decision_close,
                                "from": [prev.bottom, prev.top],
                                "to": [s.bottom, s.top],
                            }
                        )
                    if prev.strength != s.strength or prev.strength_class != s.strength_class:
                        events.append(
                            {
                                "pool_id": pid,
                                "event": "POOL_STRENGTH_CHANGE",
                                "decision_close": s.decision_close,
                                "from": [prev.strength, prev.strength_class],
                                "to": [s.strength, s.strength_class],
                            }
                        )
                else:
                    events.append(
                        {
                            "pool_id": pid,
                            "event": "POOL_REMAINS_ACTIVE",
                            "decision_close": s.decision_close,
                        }
                    )
            prev = s
    return events


def build_membership_timeline(
    closes: list[datetime],
    pd: int,
    *,
    client,
    database: str,
) -> tuple[list[dict], set[str]]:
    """Active set per close; detect POOL_LEAVES_ACTIVE between publications."""
    timeline_rows: list[dict] = []
    prev_active: set[str] = set()
    all_seen: set[str] = set()
    hcfg = resolve_historical_pd_config(pd)
    for dc in closes:
        st = load_historical_pool_state_at_close(
            dc,
            pool_detail=pd,
            client=client,
            database=database,
            include_remaining=False,
        )
        dc_iso = _iso_z(dc)
        members = [canonical_active_member(m) for m in st.active_members]
        active_ids = {str(m["pool_id"]) for m in members}
        for pid in prev_active - active_ids:
            timeline_rows.append(
                {
                    "decision_close": dc_iso,
                    "pool_id": pid,
                    "transition": "POOL_LEAVES_ACTIVE",
                    "pd": pd,
                }
            )
        for pid in active_ids - prev_active:
            timeline_rows.append(
                {
                    "decision_close": dc_iso,
                    "pool_id": pid,
                    "transition": "POOL_BECOMES_ACTIVE" if pid not in all_seen else "POOL_REAPPEARS_ACTIVE",
                    "pd": pd,
                }
            )
        all_seen |= active_ids
        for m in members:
            timeline_rows.append(
                {
                    "decision_close": dc_iso,
                    "pd": pd,
                    "original_pool_id": m["pool_id"],
                    "side": m.get("side"),
                    "subtype": _subtype(str(m["pool_id"])),
                    "bottom": m["lower_bound"],
                    "top": m["upper_bound"],
                    "strength": m.get("strength"),
                    "strength_class": m.get("strength_class"),
                    "known_at": m.get("known_at"),
                    "is_active": True,
                    "snapshot_id": st.snapshot_id,
                    "source_production_line": hcfg.pipeline_line_id,
                    "config_hash": hcfg.config_hash,
                }
            )
        prev_active = active_ids
    return timeline_rows, all_seen


def scan_touches(
    pools: list[dict],
    m1: dict[datetime, dict],
    *,
    window_start: datetime,
    window_end: datetime,
    only_before: datetime | None = None,
) -> list[dict]:
    events: list[dict] = []
    end = only_before or window_end
    for p in pools:
        pid = p["pool_id"]
        b, t = float(p["bottom"]), float(p["top"])
        touches: list[dict] = []
        for k in sorted(m1):
            if k < window_start or k > end:
                continue
            bar = m1[k]
            if candle_touches_pool(bar["low"], bar["high"], b, t):
                touches.append(
                    {
                        "touch_time_1m_open": _iso_z(k),
                        "candle_low": bar["low"],
                        "candle_high": bar["high"],
                        "active_at_touch": p.get("is_active", True),
                    }
                )
        if not touches:
            events.append({"pool_id": pid, "side": p.get("side"), "first_touch": None, "touch_count": 0})
        else:
            events.append(
                {
                    "pool_id": pid,
                    "side": p.get("side"),
                    "bottom": b,
                    "top": t,
                    "first_touch": touches[0]["touch_time_1m_open"],
                    "last_touch": touches[-1]["touch_time_1m_open"],
                    "touch_count": len(touches),
                    "touches": touches[:20],
                }
            )
    return events


def compute_ema_history(bars15: list[dict]) -> list[dict]:
    closes = [float(b["close"]) for b in bars15]
    e9 = ema_series(closes, 9)
    e20 = ema_series(closes, 20)
    out: list[dict] = []
    last_bull: str | None = None
    last_bear: str | None = None
    prev_spread: float | None = None
    for i, bar in enumerate(bars15):
        row = {
            "decision_close": _iso_z(_utc(bar["close_time"])),
            "open": bar["open"],
            "high": bar["high"],
            "low": bar["low"],
            "close": bar["close"],
            "ema9": e9[i],
            "ema20": e20[i],
        }
        if e9[i] is not None and e20[i] is not None:
            spread = float(e9[i]) - float(e20[i])
            row["ema9_ema20_spread"] = spread
            if i > 0 and e9[i - 1] is not None and e20[i - 1] is not None:
                prev = float(e9[i - 1]) - float(e20[i - 1])
                row["ema9_slope"] = float(e9[i]) - float(e9[i - 1])
                row["ema20_slope"] = float(e20[i]) - float(e20[i - 1])
                if prev <= 0 < spread:
                    row["bullish_cross"] = True
                    last_bull = row["decision_close"]
                elif prev >= 0 > spread:
                    row["bearish_cross"] = True
                    last_bear = row["decision_close"]
                else:
                    row["bullish_cross"] = False
                    row["bearish_cross"] = False
            row["last_bullish_cross_close"] = last_bull
            row["last_bearish_cross_close"] = last_bear
            prev_spread = spread
        out.append(row)
    return out


def feature_hash(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def pools_at_close(
    timeline: list[dict],
    decision_close: str,
    *,
    side: str | None = None,
) -> list[dict]:
    rows = [r for r in timeline if r.get("decision_close") == decision_close and r.get("original_pool_id")]
    if side:
        rows = [r for r in rows if r.get("side") == side]
    return rows


def lower_gap_metrics(lowers: list[dict], price: float) -> dict:
    below = sorted([l for l in lowers if float(l["top"]) < price], key=lambda x: -float(x["top"]))
    clusters = merge_interval_clusters(
        [{"pool_id": l["original_pool_id"], "bottom": l["bottom"], "top": l["top"]} for l in below]
    )
    nearest = below[0] if below else None
    gap_a = (price - float(nearest["top"])) / price * 100.0 if nearest else None
    gaps_b: list[float] = []
    for i in range(len(clusters) - 1):
        upper_c = clusters[i]
        lower_c = clusters[i + 1]
        if float(lower_c["top"]) < float(upper_c["bottom"]):
            gaps_b.append((float(upper_c["bottom"]) - float(lower_c["top"])) / price * 100.0)
    return {
        "price": price,
        "nearest_lower_top": nearest["top"] if nearest else None,
        "gap_price_to_nearest_lower_pct": gap_a,
        "independent_lower_clusters": len(clusters),
        "cluster_gaps_pct": gaps_b,
    }
