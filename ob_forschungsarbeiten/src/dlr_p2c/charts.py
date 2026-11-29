"""P2C charts. Every panel is computed from the saved event tables."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LogNorm

from src.dlr_p2c.replay_features import N_TICKS, TICK_HI, TICK_LO


def _save(fig, path: Path) -> None:
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def chart_causality(path: Path, rows: list[dict]) -> None:
    cats = ["bid_decrease", "ask_decrease", "bid_increase", "ask_increase"]
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharey=True)
    for ax, cat in zip(axes.ravel(), cats):
        chosen = [r for r in rows if r["event_category"] == cat]
        series = [
            [r["concurrent_return_pct"] for r in chosen],
            [r["original_return_5s"] for r in chosen],
            [r["corrected_return_5s"] for r in chosen],
            [r["delay_1_return_5s"] for r in chosen],
        ]
        ax.boxplot(series, tick_labels=["concurrent", "P2B 5s", "from T1", "delay 1s"], showfliers=False)
        ax.axhline(0, color="gray", lw=0.5)
        ax.set_title(f"{cat}  N={len(chosen)}")
        ax.set_ylabel("%")
    fig.suptitle("Ursprüngliche Returns enthalten die Bewegung während der Ereignisbildung")
    _save(fig, path)


def chart_delays(path: Path, grid: list[dict]) -> None:
    cats = ["bid_decrease", "ask_decrease", "bid_increase", "ask_increase"]
    delays = [0, 1, 2, 5, 10]
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharey=True)
    for ax, cat in zip(axes.ravel(), cats):
        for horizon, color in ((5, "#1b4f72"), (300, "#a04000")):
            ys = []
            ns = []
            for delay in delays:
                row = next(r for r in grid if r["category"] == cat and r["horizon_s"] == horizon and r["delay_s"] == delay and r["variant"] == "causal")
                ys.append(0 if row["hit_rate"] is None else row["hit_rate"] * 100)
                ns.append(row["n_scored"])
            ax.plot(delays, ys, marker="o", color=color, label=f"{horizon}s")
            for x, y, n in zip(delays, ys, ns):
                ax.text(x, y + 1.5, str(n), fontsize=7, ha="center")
        ax.axhline(50, color="gray", lw=0.4)
        ax.set_ylim(0, 100)
        ax.set_title(cat)
        ax.set_xlabel("Verzögerung s")
        ax.set_ylabel("Richtungsquote %")
        ax.legend(fontsize=7)
    fig.suptitle("Kausale Richtungsquote. N steht an den Punkten. Unverändert zählt nicht als Treffer.")
    _save(fig, path)


def chart_crash(path: Path, rows: list[dict]) -> None:
    cats = ["bid_decrease", "ask_increase"]
    slices = ["full_day", "crash_only", "excluding_crash_and_horizon_overlap"]
    fig, ax = plt.subplots(figsize=(10, 5))
    width = 0.35
    for i, cat in enumerate(cats):
        ys = []
        labels = []
        for sl in slices:
            row = next(r for r in rows if r["category"] == cat and r["slice"] == sl and int(r["horizon_s"]) == 5)
            ys.append(float(row["hit_rate"]) * 100 if row["hit_rate"] else 0)
            labels.append(f"{sl}\nN={row['n_scored']}")
        ax.bar(np.arange(3) + i * width, ys, width=width, label=cat)
    ax.set_xticks(np.arange(3) + width / 2)
    ax.set_xticklabels(["voller Tag", "nur 14:15–15:15", "ohne dieses Fenster"], fontsize=8)
    ax.set_ylabel("kausale 5s-Quote %")
    ax.set_ylim(0, 100)
    ax.legend()
    ax.set_title("Dasselbe retrospektive Top-N, kausal ab T1. Das Fenster ist nachträglich gewählt.")
    _save(fig, path)


def chart_baselines(path: Path, rows: list[dict]) -> None:
    wanted = [
        "B_momentum_10s_delay_1",
        "C_concurrent_delay_1",
        "D_trade_delta_delay_1",
        "E_static_imbalance_delay_1",
        "F_book_change_category_delay_1",
    ]
    fig, ax = plt.subplots(figsize=(10, 5))
    ys = []
    labels = []
    for name in wanted:
        row = next(r for r in rows if r.get("baseline") == name)
        ys.append(float(row["hit_rate"]) * 100)
        labels.append(f"{name}\nN={row['n_scored']}")
    ax.bar(range(len(ys)), ys, color="#1b4f72")
    ax.set_xticks(range(len(ys)))
    ax.set_xticklabels(labels, fontsize=7)
    ax.set_ylim(0, 100)
    ax.axhline(50, color="gray", lw=0.4)
    ax.set_ylabel("% richtige Richtung")
    ax.set_title("Dieselben 75 Ereignisse, Delay 1s, Horizont 5s")
    _save(fig, path)


def chart_stable(path: Path, rows: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(10, 5))
    groups = ["unchanged", "at_most_1_tick", "at_most_2_ticks"]
    cats = ["bid_decrease", "ask_increase"]
    width = 0.35
    for i, cat in enumerate(cats):
        ys = []
        for group in groups:
            row = next(r for r in rows if r["group"] == group and r["category"] == cat)
            ys.append(0 if not row["hit_rate"] else float(row["hit_rate"]) * 100)
        ax.bar(np.arange(3) + i * width, ys, width=width, label=cat)
        for x, group in enumerate(groups):
            row = next(r for r in rows if r["group"] == group and r["category"] == cat)
            ax.text(x + i * width, 2, f"N={row['n_input']}", ha="center", fontsize=7)
    ax.set_xticks(np.arange(3) + width / 2)
    ax.set_xticklabels(["Mid unverändert", "höchstens 1 Tick", "höchstens 2 Ticks"])
    ax.set_ylim(0, 100)
    ax.legend()
    ax.set_title("Kausale 5s-Quote, nur Ereignisse mit kleinem Concurrent Return")
    _save(fig, path)


def chart_heatmap(path: Path, heat: np.ndarray, mid: np.ndarray, day_label: str) -> None:
    fig, ax = plt.subplots(figsize=(12, 5))
    cmap = plt.get_cmap("viridis").copy()
    cmap.set_bad("#d0d0d0")
    positive = heat[np.isfinite(heat) & (heat > 0)]
    vmax = float(np.quantile(positive, 0.999)) if positive.size else 1
    extent = [0, 24, TICK_LO / 100_000, TICK_HI / 100_000]
    image = ax.imshow(np.ma.masked_invalid(heat), origin="lower", aspect="auto", extent=extent, cmap=cmap, norm=LogNorm(vmin=200, vmax=max(vmax, 201)))
    step = 30
    x = np.arange(0, mid.size, step)[: heat.shape[1]]
    ax.plot(x / 3600, mid[::step][: heat.shape[1]], color="white", lw=0.7)
    finite = mid[np.isfinite(mid)]
    ax.set_ylim(float(finite.min()) - 0.0015, float(finite.max()) + 0.0015)
    fig.colorbar(image, ax=ax).set_label("USDT")
    ax.set_title(f"{day_label} — Snapshot alle 30 s, absolute Preise, log USDT")
    ax.set_xlabel("Stunde UTC")
    ax.set_ylabel("Preis")
    _save(fig, path)


def chart_days(path: Path, rows: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(10, 5))
    labels = [f"{r['date']}\n{r['event_category']}\nN={r['event_count']}" for r in rows]
    ys = [0 if r["direction_hit_rate"] in ("", None) else float(r["direction_hit_rate"]) * 100 for r in rows]
    ax.bar(range(len(rows)), ys)
    ax.set_xticks(range(len(rows)))
    ax.set_xticklabels(labels, fontsize=7)
    ax.set_ylim(0, 100)
    ax.axhline(50, color="gray", lw=0.4)
    ax.set_ylabel("Richtungsquote %")
    ax.set_title("Getrennte Varianten, jeweils Delay 1 s und Horizont 5 s. Nicht gepoolt.")
    _save(fig, path)


def chart_zones(path: Path, rows: list[dict]) -> None:
    labels = ["0-0.10", "0.10-0.25", "0.25-0.50", "0.50-0.75", "0.75-1", "1-1.50", "1.50-2"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 5), sharey=True)
    for ax, side in zip(axes, ("bid", "ask")):
        for day, color in (("2026-11-27", "#1b4f72"), ("2026-11-26", "#b9770e")):
            chosen = [r for r in rows if r["day"] == day and r["side"] == side]
            chosen = sorted(chosen, key=lambda r: labels.index(r["zone"]))
            ax.plot(range(7), [float(r["median_share"]) * 100 for r in chosen], marker="o", color=color, label=day)
        ax.set_xticks(range(7))
        ax.set_xticklabels(labels, rotation=40, ha="right", fontsize=7)
        ax.set_title(side)
        ax.legend(fontsize=7)
        ax.set_ylabel("Median-Anteil bis 2 %")
    fig.suptitle("Distanzzonen, nicht überlappend")
    _save(fig, path)


def chart_persistence(path: Path, payload: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for ax, day in zip(axes, payload):
        block = payload[day]["60"]
        labels = ["moving", "persistent", "uncertain"]
        for i, side in enumerate(("bid", "ask")):
            ys = [block[side][name] for name in labels]
            ax.bar(np.arange(3) + i * 0.35, ys, width=0.35, label=side)
        ax.set_xticks(np.arange(3) + 0.17)
        ax.set_xticklabels(labels)
        ax.set_title(day + " 60s")
        ax.legend(fontsize=7)
    fig.suptitle("Rückwärtsfenster der Zone 0,25–0,50 %. Uncertain ist eine eigene Klasse.")
    _save(fig, path)
