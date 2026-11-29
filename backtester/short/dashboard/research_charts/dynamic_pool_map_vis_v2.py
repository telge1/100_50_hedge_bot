"""Phase 6XS-VIS2 — improved historical liquidity map rendering."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LogNorm  # noqa: E402
import numpy as np  # noqa: E402

from research_charts.dynamic_liquidity_landscape_v1 import detect_bridge_candidates
from research_charts.historical_lmv2_frozen_short_signal_v1 import _iso_z, parse_decision_close
from research_charts.historical_pool_map_vis_v1 import (
    PoolLifetime,
    build_lifetimes,
    ema_on_grid,
    grid_window,
    load_bars,
)
from research_charts.liquidity_context_engine_v1 import candle_touches_pool

VIS2_VERSION = "dynamic_pool_map_vis_v2"
LOCAL_PAD_PCT = 3.0
FIG_W = 20
FIG_H_FULL = 6
FIG_H_LOCAL = 5
DPI = 130

STYLE = {
    "figure.facecolor": "#0f1116",
    "axes.facecolor": "#161a22",
    "axes.edgecolor": "#888",
    "axes.labelcolor": "#e8e8e8",
    "text.color": "#f0f0f0",
    "xtick.color": "#ccc",
    "ytick.color": "#ccc",
    "grid.color": "#333",
}


def apply_dark():
    plt.rcParams.update(STYLE)


def local_ylim(bars: list[dict], pad_pct: float = LOCAL_PAD_PCT, asof_idx: int | None = None) -> tuple[float, float]:
    """Display-only zoom; full pool geometry unchanged."""
    if asof_idx is not None:
        subset = bars[: asof_idx + 1]
    else:
        subset = bars
    lo = min(float(b["low"]) for b in subset)
    hi = max(float(b["high"]) for b in subset)
    mid = (lo + hi) / 2
    pad = mid * pad_pct / 100.0
    return lo - pad, hi + pad


def full_ylim(bars: list[dict], lifetimes: dict[str, PoolLifetime]) -> tuple[float, float]:
    closes = [float(b["close"]) for b in bars]
    ymin, ymax = min(closes) * 0.95, max(closes) * 1.05
    if lifetimes:
        ymin = min(ymin, min(p.bottom for p in lifetimes.values()))
        ymax = max(ymax, max(p.top for p in lifetimes.values()))
    return ymin, ymax


def draw_pools(ax, lifetimes: dict[str, PoolLifetime], zorder: int = 2) -> int:
    n = 0
    for pl in lifetimes.values():
        t0 = mdates.date2num(pl.display_start())
        t1 = mdates.date2num(pl.display_end())
        if pl.side == "upper":
            col = (0.95, 0.45, 0.25, 0.28)
        else:
            col = (0.25, 0.75, 0.95, 0.28)
        ax.add_patch(plt.Rectangle((t0, pl.bottom), t1 - t0, pl.top - pl.bottom, facecolor=col, edgecolor="none", zorder=zorder))
        n += 1
    return n


def draw_price_emas(ax, grid: list[datetime], bars: list[dict], emas: dict[str, list]) -> None:
    times = [mdates.date2num(dc) for dc in grid]
    closes = [float(b["close"]) for b in bars]
    ax.plot(times, closes, color="white", linewidth=1.4, label="close", zorder=6)
    for key, color in [("ema9", "#5dade2"), ("ema20", "#58d68d"), ("ema59", "#f4d03f"), ("ema200", "#e74c3c")]:
        vals = emas.get(key, [])
        if vals:
            ax.plot(times, [v if v is not None else np.nan for v in vals], color=color, linewidth=0.9, label=key, zorder=5)


def compute_density(
    grid: list[datetime],
    lifetimes: dict[str, PoolLifetime],
    ymin: float,
    ymax: float,
    bins: int = 160,
    side: str | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    edges = np.linspace(ymin, ymax, bins + 1)
    heat = np.zeros((len(grid), bins))
    for ti, dc in enumerate(grid):
        t_num = mdates.date2num(dc)
        for pl in lifetimes.values():
            if side and pl.side != side:
                continue
            t0 = mdates.date2num(pl.display_start())
            t1 = mdates.date2num(pl.display_end())
            if t0 <= t_num <= t1:
                bi_lo = np.searchsorted(edges, pl.bottom, side="left")
                bi_hi = np.searchsorted(edges, pl.top, side="right")
                heat[ti, bi_lo:bi_hi] += 1.0
    return heat, edges


def render_density_panel(
    ax,
    grid: list[datetime],
    bars: list[dict],
    lifetimes: dict[str, PoolLifetime],
    ymin: float,
    ymax: float,
    vmax_global: float,
    title: str,
) -> tuple[float, Any]:
    heat_u, edges = compute_density(grid, lifetimes, ymin, ymax, side="upper")
    heat_l, _ = compute_density(grid, lifetimes, ymin, ymax, side="lower")
    heat = heat_u + heat_l
    vmax = max(vmax_global, 1.0)
    # quantile floor so weak areas remain visible
    vmin = max(0.15, float(np.percentile(heat[heat > 0], 5)) if np.any(heat > 0) else 0.15)
    extent = [mdates.date2num(grid[0]), mdates.date2num(grid[-1]), ymin, ymax]
    im = ax.imshow(
        heat.T,
        aspect="auto",
        origin="lower",
        extent=extent,
        cmap="inferno",
        norm=LogNorm(vmin=vmin, vmax=vmax),
        alpha=0.92,
        zorder=1,
    )
    times = [mdates.date2num(dc) for dc in grid]
    closes = [float(b["close"]) for b in bars]
    ax.plot(times, closes, color="white", linewidth=1.0, zorder=3)
    ax.set_ylim(ymin, ymax)
    ax.set_title(title, fontsize=11)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    return float(heat.max()), im


def collect_events_simple(cache, grid: list[datetime], bars: list[dict], pd: int, regime_by_dc: dict) -> list[dict]:
    events: list[dict] = []
    prev_m: dict[str, dict] = {}
    for i, dc in enumerate(grid):
        members = cache.members(dc, pd)
        cur = {m["pool_id"]: m for m in members}
        bar = bars[i] if i < len(bars) else {}
        for pid in set(cur) - set(prev_m):
            events.append({"t": _iso_z(dc), "kind": "birth", "pool_id": pid, "side": cur[pid].get("side")})
        for pid in set(prev_m) - set(cur):
            events.append({"t": _iso_z(dc), "kind": "active_loss", "pool_id": pid, "side": prev_m[pid].get("side")})
        if bar:
            lo, hi = float(bar["low"]), float(bar["high"])
            for pid, m in cur.items():
                if candle_touches_pool(lo, hi, float(m["lower_bound"]), float(m["upper_bound"])):
                    events.append({"t": _iso_z(dc), "kind": "touch", "pool_id": pid, "side": m.get("side")})
        if prev_m:
            dyn = {
                "new_upper_ids": sorted(k for k in set(cur) - set(prev_m) if cur[k].get("side") == "upper"),
                "new_lower_ids": sorted(k for k in set(cur) - set(prev_m) if cur[k].get("side") == "lower"),
            }
            price = float(bar.get("close", 0))
            reg = regime_by_dc.get(_iso_z(dc), "")
            for side in ("upper", "lower"):
                bridges = detect_bridge_candidates(dyn, reg, price, cur, side)
                for b in bridges:
                    events.append({"t": _iso_z(dc), "kind": "bridge", "pool_id": b.get("pool_id"), "side": side})
        prev_m = cur
    return events


def plot_events(ax, events: list[dict], yref: float) -> None:
    sym = {"birth": "+", "active_loss": "x", "touch": "o", "bridge": "^"}
    col = {"birth": "#0f0", "active_loss": "#f55", "touch": "#fff", "bridge": "#ff0"}
    for e in events:
        t = mdates.date2num(parse_decision_close(e["t"]))
        ax.scatter([t], [yref], marker=sym.get(e["kind"], "."), s=18, c=col.get(e["kind"], "#aaa"), zorder=7, alpha=0.7)


def render_raw_panel(ax, grid, bars, emas, lifetimes, ymin, ymax, title, events: list[dict] | None = None):
    draw_pools(ax, lifetimes)
    draw_price_emas(ax, grid, bars, emas)
    if events:
        mid = (ymin + ymax) / 2
        plot_events(ax, events, mid)
    ax.set_ylim(ymin, ymax)
    ax.set_title(title, fontsize=11)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    ax.grid(True, alpha=0.25)


def render_bundle(
    out_dir: Path,
    stem: str,
    grid: list[datetime],
    bars: list[dict],
    emas: dict,
    lifetimes: dict[str, PoolLifetime],
    events: list[dict],
    vmax_density: float,
    pd: int = 10,
) -> dict[str, Any]:
    apply_dark()
    y_full = full_ylim(bars, lifetimes)
    y_local = local_ylim(bars)
    paths = {}
    # full raw
    fig, ax = plt.subplots(figsize=(FIG_W, FIG_H_FULL))
    render_raw_panel(ax, grid, bars, emas, lifetimes, *y_full, f"{stem} FULL | PD{pd}", events)
    fig.autofmt_xdate()
    p = out_dir / f"{stem}_full.png"
    fig.savefig(p, dpi=DPI, facecolor=STYLE["figure.facecolor"])
    plt.close(fig)
    paths["full"] = str(p)
    # local raw
    fig, ax = plt.subplots(figsize=(FIG_W, FIG_H_LOCAL))
    render_raw_panel(ax, grid, bars, emas, lifetimes, *y_local, f"{stem} LOCAL ±{LOCAL_PAD_PCT}% (display only)", events)
    fig.autofmt_xdate()
    p = out_dir / f"{stem}_local_raw.png"
    fig.savefig(p, dpi=DPI, facecolor=STYLE["figure.facecolor"])
    plt.close(fig)
    paths["local_raw"] = str(p)
    # local density
    fig, ax = plt.subplots(figsize=(FIG_W, FIG_H_LOCAL))
    mx, im = render_density_panel(ax, grid, bars, lifetimes, *y_local, vmax_density, f"{stem} density LogNorm")
    cbar = fig.colorbar(im, ax=ax, fraction=0.02, pad=0.01)
    cbar.set_label("overlap count (pool IDs)")
    fig.autofmt_xdate()
    p = out_dir / f"{stem}_local_density.png"
    fig.savefig(p, dpi=DPI, facecolor=STYLE["figure.facecolor"])
    plt.close(fig)
    paths["local_density"] = str(p)
    return {"paths": paths, "pools": len(lifetimes), "y_full_span_pct": (y_full[1] - y_full[0]) / bars[0]["close"] * 100, "density_max": mx}


def render_structure_evolution(out_path: Path, grid: list[datetime], cache, pd: int, bars: list[dict], bars_by_ct: dict) -> None:
    apply_dark()
    metrics = {k: [] for k in ("upper_n", "lower_n", "births", "losses", "max_overlap_u", "max_overlap_l", "union_u", "union_l")}
    prev = {}
    from research_charts.dynamic_liquidity_landscape_v1 import build_landscape_snapshot

    for dc in grid:
        members = cache.members(dc, pd)
        cur = {m["pool_id"]: m for m in members}
        b = bars_by_ct.get(dc, {})
        price = float(b.get("close", 0))
        snap = build_landscape_snapshot(dc, price, members, pd=pd, dedupe_micro=True)
        metrics["upper_n"].append(sum(1 for m in members if m.get("side") == "upper"))
        metrics["lower_n"].append(sum(1 for m in members if m.get("side") == "lower"))
        metrics["births"].append(len(set(cur) - set(prev)))
        metrics["losses"].append(len(set(prev) - set(cur)))
        metrics["max_overlap_u"].append(snap["upper"]["max_overlap_depth"])
        metrics["max_overlap_l"].append(snap["lower"]["max_overlap_depth"])
        metrics["union_u"].append(snap["upper"]["union_coverage_width"])
        metrics["union_l"].append(snap["lower"]["union_coverage_width"])
        prev = cur
    times = [mdates.date2num(dc) for dc in grid]
    fig, axes = plt.subplots(4, 1, figsize=(FIG_W, 12), sharex=True)
    axes[0].plot(times, metrics["upper_n"], label="upper active", color="#e67e22")
    axes[0].plot(times, metrics["lower_n"], label="lower active", color="#3498db")
    axes[0].legend(fontsize=8)
    axes[0].set_title("ACTIVE pool ID counts")
    axes[1].bar(times, metrics["births"], width=0.0008, color="#2ecc71", label="births")
    axes[1].bar(times, [-x for x in metrics["losses"]], width=0.0008, color="#e74c3c", label="losses")
    axes[1].legend(fontsize=8)
    axes[1].set_title("Births / ACTIVE losses per 15m")
    axes[2].plot(times, metrics["max_overlap_u"], label="upper overlap depth", color="#e67e22")
    axes[2].plot(times, metrics["max_overlap_l"], label="lower overlap depth", color="#3498db")
    axes[2].legend(fontsize=8)
    axes[3].plot(times, metrics["union_u"], label="upper union width", color="#e67e22")
    axes[3].plot(times, metrics["union_l"], label="lower union width", color="#3498db")
    axes[3].legend(fontsize=8)
    for ax in axes:
        ax.grid(True, alpha=0.2)
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    fig.suptitle("Pool structure evolution (causal as-of each bar)", color="white")
    fig.autofmt_xdate()
    fig.savefig(out_path, dpi=DPI, facecolor=STYLE["figure.facecolor"])
    plt.close(fig)
