"""PNG charts for DLR-P2B. Absolute prices stay on a fixed axis."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LogNorm, Normalize

from src.dlr_p2b.pass_day import N_TICKS, TICK_HI, TICK_LO

ZONE_LABELS = ("0–0.10%", "0.10–0.25%", "0.25–0.50%", "0.50–0.75%", "0.75–1%", "1–1.50%", "1.50–2%")


def _stamp(idx: int, day0_ms: int) -> str:
    return datetime.fromtimestamp(day0_ms / 1000 + idx, tz=timezone.utc).strftime("%H:%M:%S")


def _scale(grids: list[np.ndarray]) -> tuple[float, float, float]:
    parts = []
    for grid in grids:
        sample = grid[::8, ::4]
        parts.append(sample.ravel())
    values = np.concatenate(parts)
    values = values[np.isfinite(values) & (values > 0)]
    linear_max = float(np.quantile(values, 0.99))
    log_max = float(np.quantile(values, 0.999))
    log_min = float(max(200.0, np.quantile(values, 0.05)))
    return linear_max, log_min, log_max


def _draw_heat(ax, grid: np.ndarray, start: int, *, linear_max: float, log: bool, log_min: float, log_max: float):
    cmap = plt.get_cmap("viridis").copy()
    cmap.set_bad("#d0d0d0")
    cmap.set_under("#101010")
    if log:
        norm = LogNorm(vmin=log_min, vmax=log_max)
    else:
        norm = Normalize(vmin=0, vmax=linear_max)
    extent = [0, grid.shape[1], TICK_LO / 100_000, TICK_HI / 100_000]
    image = ax.imshow(
        np.ma.masked_invalid(grid),
        origin="lower",
        aspect="auto",
        extent=extent,
        cmap=cmap,
        norm=norm,
        interpolation="nearest",
    )
    return image


def _overlay(ax, start: int, count: int, mid, bid, ask, far_b, far_a, with_touch: bool, step: int = 1) -> None:
    x = np.arange(count)
    sl = slice(start, start + count * step, step)
    ax.plot(x, mid[sl], color="white", lw=0.8, label="Mid")
    if with_touch:
        ax.plot(x, bid[sl], color="#7dffb3", lw=0.4, label="Best Bid")
        ax.plot(x, ask[sl], color="#ffb4b4", lw=0.4, label="Best Ask")
    ax.plot(x, far_b[sl], color="white", lw=0.3, ls="--", alpha=0.7)
    ax.plot(x, far_a[sl], color="white", lw=0.3, ls="--", alpha=0.7)
    finite = mid[sl]
    finite = finite[np.isfinite(finite)]
    pad = 0.0015
    ax.set_ylim(float(finite.min()) - pad, float(finite.max()) + pad)
    ax.set_ylabel("Preis")


def save_heatmap(path: Path, grid, start: int, day0_ms: int, mid, bid, ask, far_b, far_a, title: str, scales, with_touch: bool, step: int = 1) -> None:
    linear_max, log_min, log_max = scales
    fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
    for ax, log, label in ((axes[0], False, "linear"), (axes[1], True, "log")):
        image = _draw_heat(ax, grid, start, linear_max=linear_max, log=log, log_min=log_min, log_max=log_max)
        _overlay(ax, start, grid.shape[1], mid, bid, ask, far_b, far_a, with_touch and not log, step)
        fig.colorbar(image, ax=ax, fraction=0.02, pad=0.01).set_label("USDT je Preislevel")
        ax.set_title(f"{title} — {label}")
    tick_step = max(grid.shape[1] // 6, 1)
    ticks = np.arange(0, grid.shape[1], tick_step)
    axes[1].set_xticks(ticks)
    axes[1].set_xticklabels([_stamp(start + int(t) * step, day0_ms) for t in ticks], rotation=30, ha="right")
    axes[1].set_xlabel("UTC")
    fig.text(0.01, 0.01, "Grau: ausserhalb des sichtbaren Buchs, nicht als Null gezeichnet. Dunkle Felder innen: beobachtetes leeres Level.", fontsize=7)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def save_crash(path, bundle, day0_ms, scales) -> None:
    start, end = 51_300, 54_900
    sl = slice(start, end)
    x = np.arange(end - start)
    fig, axes = plt.subplots(6, 1, figsize=(12, 14), sharex=True)
    image = _draw_heat(axes[0], bundle["heat"]["crash"], start, linear_max=scales[0], log=True, log_min=scales[1], log_max=scales[2])
    _overlay(axes[0], start, end - start, bundle["mid"], bundle["best_bid"], bundle["best_ask"], bundle["far_bid"], bundle["far_ask"], False)
    fig.colorbar(image, ax=axes[0], fraction=0.02).set_label("USDT")
    axes[0].set_title("14:15–15:15 UTC — Snapshot je Sekunde, log USDT")
    axes[1].plot(x, bundle["mid"][sl], color="black", lw=0.8)
    axes[1].set_ylabel("Mid")
    axes[2].plot(x, bundle["depth_bid"][sl] / 1e6, label="Bid −1%", color="#1b7f4e")
    axes[2].plot(x, bundle["depth_ask"][sl] / 1e6, label="Ask +1%", color="#a33b3b")
    axes[2].legend(loc="upper right", fontsize=8)
    axes[2].set_ylabel("Mio USDT")
    axes[3].plot(x, bundle["win_bid"][sl] / 1e6, label="Bid Fenster", color="#1b7f4e")
    axes[3].plot(x, bundle["win_ask"][sl] / 1e6, label="Ask Fenster", color="#a33b3b")
    axes[3].legend(loc="upper right", fontsize=8)
    axes[3].set_ylabel("Fenster")
    axes[4].plot(x, bundle["book_bid"][sl] / 1e6, label="Bid Buch", color="#1b7f4e")
    axes[4].plot(x, bundle["book_ask"][sl] / 1e6, label="Ask Buch", color="#a33b3b")
    axes[4].legend(loc="upper right", fontsize=8)
    axes[4].set_ylabel("Buch")
    axes[5].plot(x, bundle["buy"][sl] / 1e3, label="Kauf", color="#1b7f4e")
    axes[5].plot(x, bundle["sell"][sl] / 1e3, label="Verkauf", color="#a33b3b")
    axes[5].legend(loc="upper right", fontsize=8)
    axes[5].set_ylabel("Tsd USDT")
    ticks = np.arange(0, end - start, 600)
    axes[5].set_xticks(ticks)
    axes[5].set_xticklabels([_stamp(start + int(t), day0_ms) for t in ticks])
    axes[5].set_xlabel("UTC")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def save_fixed(path, fixed_rows, bundle, day0_ms) -> None:
    rows = [row for row in fixed_rows if row["ref_idx"] == 52_200 and row["distance"] == "1/100"]
    if not rows:
        return
    x = np.array([row["idx"] - 52_200 for row in rows])
    fig, axes = plt.subplots(3, 1, figsize=(12, 8), sharex=True)
    sl = slice(52_200, 52_200 + 900)
    axes[0].plot(np.arange(900), bundle["depth_bid"][sl] / 1e6, label="bewegliches Bid −1%")
    axes[0].plot(np.arange(900), bundle["depth_ask"][sl] / 1e6, label="bewegliches Ask +1%")
    axes[0].plot(x, [row["notional_on_bid"] / 1e6 for row in rows], label="Bid im festen Band")
    axes[0].plot(x, [row["notional_on_ask"] / 1e6 for row in rows], label="Ask im festen Band")
    axes[0].legend(fontsize=7, loc="upper right")
    axes[0].set_ylabel("Mio USDT")
    axes[0].set_title("Feste Grenzen von 14:30 UTC, ±1 %, gegen das mitlaufende Fenster")
    upper = [np.nan if row["remaining_to_upper"] is None else row["remaining_to_upper"] / 1e6 for row in rows]
    lower = [np.nan if row["remaining_to_lower"] is None else row["remaining_to_lower"] / 1e6 for row in rows]
    axes[1].plot(x, lower, label="Rest bis zur unteren Grenze")
    axes[1].plot(x, upper, label="Rest bis zur oberen Grenze")
    axes[1].legend(fontsize=7)
    axes[1].set_ylabel("Mio USDT")
    axes[2].plot(np.arange(900), np.nancumsum(bundle["win_bid"][sl]) / 1e6, label="Summe Fenstereffekt Bid")
    axes[2].plot(np.arange(900), np.nancumsum(bundle["book_bid"][sl]) / 1e6, label="Summe Buchänderung Bid")
    axes[2].legend(fontsize=7)
    axes[2].set_ylabel("Mio USDT")
    ticks = np.arange(0, 900, 180)
    axes[2].set_xticks(ticks)
    axes[2].set_xticklabels([_stamp(52_200 + int(t), day0_ms) for t in ticks])
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def save_zones(path, bundle, day0_ms) -> None:
    start, end = 51_300, 54_900
    x = np.arange(end - start)
    fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
    for ax, side, title in ((axes[0], 1, "Bid"), (axes[1], 0, "Ask")):
        for zone in range(7):
            ax.plot(x, bundle["zone_notional"][start:end, zone, side] / 1e6, lw=0.8, label=ZONE_LABELS[zone])
        ax.legend(fontsize=7, ncol=4, loc="upper right")
        ax.set_ylabel("Mio USDT")
        ax.set_title(f"{title}-Zonen, nicht überlappend, 14:15–15:15")
    ticks = np.arange(0, end - start, 600)
    axes[1].set_xticks(ticks)
    axes[1].set_xticklabels([_stamp(start + int(t), day0_ms) for t in ticks])
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def save_evening(path, bundle, day0_ms, scales) -> None:
    centers = (76_535, 76_739, 77_245)
    fig, axes = plt.subplots(2, 3, figsize=(13, 7))
    for col, center in enumerate(centers):
        start = center - 60
        grid = bundle["heat"]["evening_wide"][:, start - 76_440 : start - 76_440 + 240]
        image = _draw_heat(axes[0, col], grid, start, linear_max=scales[0], log=True, log_min=scales[1], log_max=scales[2])
        _overlay(axes[0, col], start, 240, bundle["mid"], bundle["best_bid"], bundle["best_ask"], bundle["far_bid"], bundle["far_ask"], True)
        axes[0, col].set_title(_stamp(center, day0_ms) + " ±")
        levels = []
        for stamp, payload in bundle["events"].items():
            if payload["from_idx"] == center:
                levels = [item for item in payload["levels"] if item["side"] == "bid"][:8]
        if levels:
            axes[1, col].barh(
                [f"{item['price']:.5f}" for item in levels][::-1],
                [item["notional_change"] / 1e3 for item in levels][::-1],
                color="#a33b3b",
            )
        axes[1, col].set_xlabel("Tsd USDT")
    fig.colorbar(image, ax=axes[0, :].tolist(), fraction=0.02).set_label("USDT")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def save_largest(path, events, day0_ms, mid) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(12, 7))
    x = np.arange(0, 86_400, 30)
    axes[0].plot(x / 3600, mid[::30], color="black", lw=0.6)
    for kind, color in (("bid_decrease", "#1b7f4e"), ("ask_decrease", "#a33b3b"), ("bid_increase", "#7dffb3"), ("ask_increase", "#ffb4b4")):
        chosen = [row for row in events if row["category"] == kind][:20]
        axes[0].scatter([row["from_idx"] / 3600 for row in chosen], [mid[row["from_idx"]] for row in chosen], s=12, c=color, label=kind)
    axes[0].legend(fontsize=7, ncol=2)
    axes[0].set_ylabel("Mid")
    axes[0].set_title("Größte 1s-Buchänderungen, ±1 %")
    bid = [row for row in events if row["category"] == "bid_decrease"][:20]
    axes[1].barh([row["from_utc"][11:19] for row in bid][::-1], [row["book_change"] / 1e6 for row in bid][::-1], color="#1b7f4e")
    axes[1].set_xlabel("Mio USDT Buchänderung Bid")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def save_response(path, summary: dict) -> None:
    labels = ["-300", "-60", "-30", "-10", "-5", "+5", "+10", "+30", "+60", "+300", "+900"]
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharex=True)
    for ax, (name, block) in zip(axes.ravel(), summary.items()):
        med = np.array(block["median"], dtype=float)
        p25 = np.array(block["p25"], dtype=float)
        p75 = np.array(block["p75"], dtype=float)
        xs = np.arange(len(labels))
        ax.fill_between(xs, p25, p75, color="#9bb7d4", alpha=0.7)
        ax.plot(xs, med, color="black", marker="o", lw=1)
        ax.axhline(0, color="gray", lw=0.4)
        ax.set_title(f"{name}  N={block['n']}")
        ax.set_ylabel("Mid %")
    for ax in axes[1]:
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=45, ha="right")
    fig.suptitle("SINGLE_DAY_EXPLORATORY_ANALYSIS — Median und Quartile, ein Handelstag")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
