"""Exploratory P3 charts. Every panel is marked as two-day research."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

MARK = "TWO_DAY_EXPLORATORY_RESEARCH_NOT_VALIDATED"


def _save(fig, path: Path) -> None:
    fig.text(0.01, 0.01, MARK, fontsize=7, color="#666666")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def chart_day(path: Path, hours: np.ndarray, mid, buy, sell, bid, ask, rel_sell, rel_buy) -> None:
    fig, axes = plt.subplots(4, 1, figsize=(12, 10), sharex=True)
    axes[0].plot(hours, mid, color="#1b4f72", lw=0.6)
    axes[0].set_ylabel("Mid")
    step = max(1, buy.size // hours.size)
    axes[1].plot(hours, buy[::step][: hours.size], color="#196f3d", lw=0.5, label="Kauf")
    axes[1].plot(hours, sell[::step][: hours.size], color="#922b21", lw=0.5, label="Verkauf")
    axes[1].legend(fontsize=7)
    axes[1].set_ylabel("USDT / s")
    axes[2].plot(hours, bid, color="#1a5276", lw=0.6, label="Bid 1 %")
    axes[2].plot(hours, ask, color="#b9770e", lw=0.6, label="Ask 1 %")
    axes[2].legend(fontsize=7)
    axes[2].set_ylabel("Widerstand")
    axes[3].plot(hours, rel_sell, color="#922b21", lw=0.6, label="rel. Verkauf")
    axes[3].plot(hours, rel_buy, color="#196f3d", lw=0.6, label="rel. Kauf")
    axes[3].legend(fontsize=7)
    axes[3].set_ylabel("Druck")
    axes[3].set_xlabel("Stunde UTC")
    fig.suptitle(path.stem)
    _save(fig, path)


def chart_scatter(path: Path, rows: list[dict]) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    for ax, pressure, impact, title in (
        (axes[0], "rel_sell", "down_impact", "Verkaufsdruck und gleichzeitige Abwärtsbewegung"),
        (axes[1], "rel_buy", "up_impact", "Kaufdruck und gleichzeitige Aufwärtsbewegung"),
    ):
        xs, ys, cs = [], [], []
        for row in rows:
            if row[pressure] is None or row[impact] is None or row["future_return"] is None:
                continue
            xs.append(row[pressure])
            ys.append(row[impact])
            cs.append(row["future_return"])
        if xs:
            points = ax.scatter(xs, ys, c=cs, s=8, cmap="coolwarm", vmin=-0.5, vmax=0.5)
            fig.colorbar(points, ax=ax).set_label("späterer 15-Minuten-Return, nur Diagnose")
        ax.set_title(title, fontsize=9)
        ax.set_xlabel("relativer Druck")
        ax.set_ylabel("gleichzeitige Preiswirkung")
    _save(fig, path)


def chart_examples(path: Path, panels: list[dict]) -> None:
    fig, axes = plt.subplots(2, 3, figsize=(12, 7), sharex=False)
    for ax, panel in zip(axes.ravel(), panels):
        ax.plot(panel["hours"], panel["mid"], color="#1b4f72", lw=0.8)
        ax.axvline(panel["decision"], color="#7b241c", lw=0.7)
        ax.axhline(panel["upper"], color="#196f3d", lw=0.6, ls="--")
        ax.axhline(panel["lower"], color="#922b21", lw=0.6, ls="--")
        ax.set_title(panel["title"], fontsize=8)
    for ax in axes.ravel()[len(panels) :]:
        ax.axis("off")
    fig.suptitle("Diagnostische Beispiele, keine Evidenz")
    _save(fig, path)


def chart_passage(path: Path, rows: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(12, 5))
    labels, upper, lower, neither = [], [], [], []
    for row in rows:
        if row["grid"] != "non_overlapping_900":
            continue
        labels.append(f"{row['day']}\n{row['variant']}\nN={row['valid_sample_count']}")
        upper.append(0 if row["upper_first_probability"] is None else row["upper_first_probability"] * 100)
        lower.append(0 if row["lower_first_probability"] is None else row["lower_first_probability"] * 100)
        neither.append(0 if row["neither_probability"] is None else row["neither_probability"] * 100)
    x = np.arange(len(labels))
    ax.bar(x, upper, label="UPPER_FIRST")
    ax.bar(x, lower, bottom=upper, label="LOWER_FIRST")
    ax.bar(x, neither, bottom=np.array(upper) + np.array(lower), label="NEITHER")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=6)
    ax.set_ylim(0, 100)
    ax.legend(fontsize=7)
    ax.set_title("±0,50 %, Delay 5 s, 15 Minuten, nicht überlappend")
    _save(fig, path)


def chart_baseline(path: Path, rows: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(10, 5))
    labels = [f"{row['name']}\nN={row['n']}" for row in rows]
    ys = [0 if row["probability"] is None else row["probability"] * 100 for row in rows]
    ax.bar(range(len(ys)), ys, color="#1b4f72")
    ax.set_xticks(range(len(ys)))
    ax.set_xticklabels(labels, fontsize=7)
    ax.set_ylim(0, 100)
    ax.set_ylabel("%")
    ax.set_title("Dieselbe nicht überlappende Stichprobe")
    _save(fig, path)


def chart_contribution(path: Path, rows: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(10, 5))
    labels = [f"{row['variant']}\nN={row['valid_sample_count']}" for row in rows]
    ys = [0 if row["state_probability"] is None else row["state_probability"] * 100 for row in rows]
    ax.bar(range(len(ys)), ys, color="#1b4f72")
    ax.set_xticks(range(len(ys)))
    ax.set_xticklabels(labels, fontsize=7)
    ax.set_ylim(0, 100)
    ax.set_title("Zusätzliche Merkmale, nicht überlappend, erwartete Seite")
    _save(fig, path)


def chart_horizons(path: Path, rows: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(8, 5))
    for name, series in rows.items():
        ax.plot([5, 10, 15, 30], series, marker="o", label=name)
    ax.axvline(15, color="#7b241c", lw=0.7, label="primär 15 min")
    ax.set_ylim(0, 100)
    ax.legend(fontsize=7)
    ax.set_ylabel("erwartete First-Passage-Quote %")
    ax.set_xlabel("Horizont Minuten")
    _save(fig, path)


def chart_forensic(path: Path, hours, mid, sell, upper, lower, decision) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
    axes[0].plot(hours, mid, color="#1b4f72")
    axes[0].axvline(decision, color="#7b241c")
    if upper:
        axes[0].axhline(upper, color="#196f3d", ls="--", lw=0.7)
        axes[0].axhline(lower, color="#922b21", ls="--", lw=0.7)
    axes[1].plot(hours, sell, color="#922b21")
    axes[1].axvline(decision, color="#7b241c")
    axes[0].set_ylabel("Mid")
    axes[1].set_ylabel("Verkauf USDT/s")
    fig.suptitle("14:39 UTC, retrospektive Diagnose")
    _save(fig, path)


def chart_delays(path: Path, rows: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(8, 5))
    for row in rows:
        ax.plot([0, 1, 5, 10, 30], row["values"], marker="o", label=f"{row['day']} {row['variant']} N={row['n']}")
    ax.set_ylim(0, 100)
    ax.legend(fontsize=7)
    ax.set_xlabel("Verzögerung s")
    ax.set_ylabel("erwartete Quote %")
    _save(fig, path)


def chart_days(path: Path, rows: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(10, 5))
    labels = [f"{row['day']}\n{row['variant']}\nN={row['n']}" for row in rows]
    ys = [0 if row["probability"] is None else row["probability"] * 100 for row in rows]
    ax.bar(range(len(ys)), ys)
    ax.set_xticks(range(len(ys)))
    ax.set_xticklabels(labels, fontsize=7)
    ax.set_ylim(0, 100)
    ax.set_title("Getrennte Tage, nicht überlappend")
    _save(fig, path)
