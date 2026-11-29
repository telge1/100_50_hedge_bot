"""Phase 6XS-VIS — full ACTIVE pool map rendering (read-only)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from research_charts.dynamic_liquidity_landscape_v1 import PoolStateCache, build_landscape_snapshot
from research_charts.historical_lmv2_frozen_short_signal_v1 import (
    _iso_z,
    _utc,
    decision_close_grid,
    parse_decision_close,
)
from research_charts.liquidity_context_engine_v1 import ema_series
from research_charts.landscape_results_audit_v1 import iter_jsonl_gz

VIS_VERSION = "historical_pool_map_vis_v1"
WARMUP_START = "2026-04-01T00:00:00Z"
UPPER_COLOR = (0.92, 0.35, 0.35, 0.22)
LOWER_COLOR = (0.35, 0.55, 0.92, 0.22)


@dataclass
class PoolLifetime:
    pool_id: str
    side: str
    bottom: float
    top: float
    known_at: datetime | None
    first_active_close: datetime
    last_active_close: datetime
    strength: float | None = None

    def display_start(self) -> datetime:
        if self.known_at and self.known_at > self.first_active_close:
            return self.known_at
        return self.first_active_close

    def display_end(self) -> datetime:
        return self.last_active_close + timedelta(minutes=15)


def grid_window(start: str, end_exclusive: str) -> list[datetime]:
    end = parse_decision_close(end_exclusive) - timedelta(minutes=15)
    return decision_close_grid(parse_decision_close(start), end)


def build_lifetimes(cache: PoolStateCache, grid: list[datetime], pd: int) -> dict[str, PoolLifetime]:
    state: dict[str, PoolLifetime] = {}
    for dc in grid:
        members = cache.members(dc, pd)
        active_ids = set()
        for m in members:
            pid = m["pool_id"]
            active_ids.add(pid)
            ka = m.get("known_at") or m.get("first_known_at")
            known = parse_decision_close(ka) if ka else None
            if pid not in state:
                state[pid] = PoolLifetime(
                    pool_id=pid,
                    side=str(m.get("side")),
                    bottom=float(m["lower_bound"]),
                    top=float(m["upper_bound"]),
                    known_at=known,
                    first_active_close=dc,
                    last_active_close=dc,
                    strength=float(m["strength"]) if m.get("strength") is not None else None,
                )
            else:
                pl = state[pid]
                pl.last_active_close = dc
                pl.bottom = float(m["lower_bound"])
                pl.top = float(m["upper_bound"])
        # pools not in active_ids keep last_active_close from previous bar (already set)
    return state


def load_bars(bars15: list[dict], grid: list[datetime]) -> list[dict]:
    by_ct = {_utc(b["close_time"]): b for b in bars15}
    return [by_ct[dc] for dc in grid if dc in by_ct]


def ema_on_grid(bars15: list[dict], grid: list[datetime]) -> dict[str, list[float | None]]:
    closed = sorted([b for b in bars15 if _utc(b["close_time"]) <= grid[-1]], key=lambda b: _utc(b["close_time"]))
    closes = [float(b["close"]) for b in closed]
    times = [_utc(b["close_time"]) for b in closed]
    series = {p: ema_series(closes, p) for p in (9, 20, 59, 200)}
    out: dict[str, list[float | None]] = {f"ema{p}": [] for p in (9, 20, 59, 200)}
    tmap = {t: i for i, t in enumerate(times)}
    for dc in grid:
        i = tmap.get(dc)
        for p in (9, 20, 59, 200):
            out[f"ema{p}"].append(series[p][i] if i is not None else None)
    return out


def render_raw_map(
    out_path: Path,
    grid: list[datetime],
    bars: list[dict],
    emas: dict[str, list],
    lifetimes: dict[str, PoolLifetime],
    title: str,
    pd: int,
) -> dict[str, Any]:
    fig, ax = plt.subplots(figsize=(16, 9))
    times = [mdates.date2num(dc) for dc in grid]
    closes = [float(b["close"]) for b in bars]
    ax.plot(times, closes, color="black", linewidth=1.0, label="close", zorder=5)
    for key, color in [("ema9", "#1f77b4"), ("ema20", "#2ca02c"), ("ema59", "#ff7f0e"), ("ema200", "#d62728")]:
        vals = emas.get(key, [])
        if vals and any(v is not None for v in vals):
            ax.plot(times, [v if v is not None else np.nan for v in vals], color=color, linewidth=0.8, label=key)
    for pl in lifetimes.values():
        t0 = mdates.date2num(pl.display_start())
        t1 = mdates.date2num(pl.display_end())
        col = UPPER_COLOR if pl.side == "upper" else LOWER_COLOR
        ax.add_patch(plt.Rectangle((t0, pl.bottom), t1 - t0, pl.top - pl.bottom, facecolor=col, edgecolor="none", zorder=1))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    ax.set_title(f"{title} | PD{pd} | {len(lifetimes)} ACTIVE pool lifetimes")
    ax.set_ylabel("Price")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(True, alpha=0.2)
    ymin = min(closes) * 0.92
    ymax = max(closes) * 1.08
    if lifetimes:
        ymin = min(ymin, min(p.bottom for p in lifetimes.values()))
        ymax = max(ymax, max(p.top for p in lifetimes.values()))
    ax.set_ylim(ymin, ymax)
    fig.autofmt_xdate()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=140, bbox_inches="tight")
    plt.close(fig)
    span_pct = (ymax - ymin) / closes[-1] * 100 if closes else 0
    return {"pools_drawn": len(lifetimes), "y_span_pct_of_price": span_pct, "path": str(out_path)}


def render_density_map(
    out_path: Path,
    grid: list[datetime],
    bars: list[dict],
    lifetimes: dict[str, PoolLifetime],
    title: str,
    pd: int,
    bins: int = 120,
) -> dict[str, Any]:
    closes = [float(b["close"]) for b in bars]
    ymin = min(min(closes), min(p.bottom for p in lifetimes.values()) if lifetimes else closes[0])
    ymax = max(max(closes), max(p.top for p in lifetimes.values()) if lifetimes else closes[0])
    edges = np.linspace(ymin, ymax, bins + 1)
    heat = np.zeros((len(grid), bins))
    for ti, dc in enumerate(grid):
        t_num = mdates.date2num(dc)
        for pl in lifetimes.values():
            t0 = mdates.date2num(pl.display_start())
            t1 = mdates.date2num(pl.display_end())
            if t0 <= t_num <= t1:
                bi_lo = np.searchsorted(edges, pl.bottom, side="left")
                bi_hi = np.searchsorted(edges, pl.top, side="right")
                heat[ti, bi_lo:bi_hi] += 1.0
    fig, ax = plt.subplots(figsize=(16, 9))
    extent = [mdates.date2num(grid[0]), mdates.date2num(grid[-1]), ymin, ymax]
    ax.imshow(
        heat.T,
        aspect="auto",
        origin="lower",
        extent=extent,
        cmap="YlOrRd",
        alpha=0.85,
        zorder=1,
    )
    times = [mdates.date2num(dc) for dc in grid]
    ax.plot(times, closes, color="black", linewidth=1.2, label="close", zorder=3)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    ax.set_title(f"{title} — overlap density | PD{pd}")
    ax.set_ylabel("Price")
    ax.legend(loc="upper left")
    fig.autofmt_xdate()
    fig.savefig(out_path, dpi=140, bbox_inches="tight")
    plt.close(fig)
    return {"max_overlap_count": float(heat.max()), "path": str(out_path)}


def overlap_by_band(lifetimes: dict[str, PoolLifetime], price: float) -> list[dict]:
    """Snapshot overlap at mid-window price reference."""
    bands = [(0, 2), (2, 5), (5, 10), (10, 20), (20, 999)]
    rows = []
    for lo, hi in bands:
        u = l = 0
        for pl in lifetimes.values():
            mid = (pl.bottom + pl.top) / 2
            dist = abs(mid - price) / price * 100
            if lo < dist <= hi or (lo == 0 and dist <= hi):
                if pl.side == "upper":
                    u += 1
                else:
                    l += 1
        rows.append({"band_pct": f"{lo}-{hi}", "upper_pools": u, "lower_pools": l})
    return rows


def parity_row(dc: datetime, cache: PoolStateCache, pd: int, in6x: Path | None) -> dict:
    members = cache.members(dc, pd)
    snap = build_landscape_snapshot(dc, float(members[0].get("lower_bound", 0) if members else 0), members, pd=pd, dedupe_micro=True)

    row = {
        "decision_close": _iso_z(dc),
        "pd": pd,
        "ssot_active_upper": sum(1 for m in members if m.get("side") == "upper"),
        "ssot_active_lower": sum(1 for m in members if m.get("side") == "lower"),
        "geom_upper_clusters": len(snap["upper"]["clusters"]),
        "geom_lower_clusters": len(snap["lower"]["clusters"]),
    }
    if in6x:
        day = _iso_z(dc)[:10]
        p = in6x / "full_landscape_snapshots" / f"{day}.jsonl.gz"
        if p.exists():
            for r in iter_jsonl_gz(p):
                if r.get("decision_close") == _iso_z(dc) and r.get("pd") == pd:
                    row["x6_upper_count"] = r.get("active_upper_count")
                    row["x6_lower_count"] = r.get("active_lower_count")
                    row["parity_ok"] = (
                        row["ssot_active_upper"] == r.get("active_upper_count")
                        and row["ssot_active_lower"] == r.get("active_lower_count")
                    )
                    break
    return row
