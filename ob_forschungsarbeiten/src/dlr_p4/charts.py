"""PNG charts for the finished validation. No trading-rule claim."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

MARK = "DLR_P4_HISTORICAL_VALIDATION_NOT_A_TRADING_RULE"


def _mark(fig) -> None:
    fig.text(0.01, 0.01, MARK, fontsize=7, color="0.35")


def _save(fig, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def chart_resources(rows: list[dict], path: Path) -> None:
    if not rows:
        return
    fig, axes = plt.subplots(2, 2, figsize=(11, 7))
    days = [row["date"][5:] for row in rows]
    x = np.arange(len(days))
    axes[0, 0].bar(x, [row.get("orderbook_bytes", 0) / 1e6 for row in rows], color="0.35")
    axes[0, 0].set_title("Orderbook MB")
    axes[0, 1].bar(x, [row.get("download_seconds", 0) for row in rows], color="0.35")
    axes[0, 1].set_title("Download seconds")
    axes[1, 0].bar(x, [row.get("replay_seconds", 0) for row in rows], color="0.35")
    axes[1, 0].set_title("Replay seconds")
    axes[1, 1].plot(x, [row.get("peak_rss_bytes", 0) / 1e6 for row in rows], marker="o")
    axes[1, 1].set_title("Peak RSS MB")
    for ax in axes.ravel():
        ax.set_xticks(x[::3], days[::3], rotation=45, fontsize=7)
    _save(fig, path)


def chart_base_rates(rows: list[dict], path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4))
    labels = ["0.25%", "0.50%", "0.75%", "1.00%"]
    keys = ["movement_025", "movement_050", "movement_075", "movement_100"]
    for i, role in enumerate(("calibration", "validation")):
        chosen = [row for row in rows if row["role"] == role]
        if not chosen:
            continue
        rates = []
        for key in keys:
            values = [row[key] for row in chosen if row.get(key) in (0, 1, 0.0, 1.0)]
            rates.append(float(np.mean(values)) if values else np.nan)
        ax.bar(np.arange(4) + i * 0.35, rates, width=0.35, label=role)
    ax.set_xticks(np.arange(4) + 0.15, labels)
    ax.legend()
    ax.set_title("15-minute target reach rate")
    _save(fig, path)


def chart_models(metrics: list[dict], path: Path) -> None:
    fig, axes = plt.subplots(1, 4, figsize=(12, 4))
    names = [row["model"] for row in metrics]
    for ax, key in zip(axes, ("brier_score", "log_loss", "roc_auc", "precision_recall_auc")):
        vals = [row.get(key) if row.get(key) is not None else np.nan for row in metrics]
        ax.bar(names, vals, color="0.4")
        ax.set_title(key)
        ax.tick_params(axis="x", labelrotation=45)
    _save(fig, path)


def chart_calibration(curves: dict, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.plot([0, 1], [0, 1], color="0.7")
    for name, rows in curves.items():
        if not rows:
            continue
        ax.plot([row["mean_predicted"] for row in rows], [row["observed_rate"] for row in rows], marker="o", label=name)
        for row in rows:
            ax.annotate(str(row["n"]), (row["mean_predicted"], row["observed_rate"]), fontsize=6, color="0.35")
    ax.legend()
    ax.set_title("Validation calibration")
    _save(fig, path)


def chart_groups(rows: list[dict], path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    keys = ["movement_025", "movement_050", "movement_075", "movement_100"]
    for ax, model in zip(axes, ("M3", "M4")):
        for group in ("LOW_ACTIVITY", "NORMAL_ACTIVITY", "HIGH_ACTIVITY"):
            chosen = [row for row in rows if row["model"] == model and row["activity_group"] == group]
            if not chosen:
                continue
            ax.plot(keys, [chosen[0].get(key) for key in keys], marker="o", label=group)
        ax.set_title(model)
        ax.tick_params(axis="x", labelrotation=30)
        ax.legend(fontsize=7)
    _save(fig, path)


def chart_incremental(daily: list[dict], interval: dict, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4))
    if daily:
        ax.bar([row["day"][5:] for row in daily], [row["brier_m3_minus_m4"] for row in daily], color="0.4")
        ax.tick_params(axis="x", labelrotation=60, labelsize=7)
    low = None if not interval else interval.get("low")
    high = None if not interval else interval.get("high")
    if low is not None:
        ax.set_title(f"Daily Brier M3-M4, 95% interval {low:.4f} to {high:.4f}")
    _save(fig, path)


def chart_excursions(rows: list[dict], path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4))
    labels = []
    ups = []
    downs = []
    for row in rows:
        if row["model"] != "M4":
            continue
        labels.append(row["activity_group"].replace("_ACTIVITY", ""))
        ups.append(row.get("median_max_up") or 0)
        downs.append(row.get("median_max_down") or 0)
    x = np.arange(len(labels))
    ax.bar(x - 0.15, ups, width=0.3, label="median up")
    ax.bar(x + 0.15, downs, width=0.3, label="median down")
    ax.set_xticks(x, labels)
    ax.legend()
    ax.set_title("M4 validation excursions")
    _save(fig, path)


def chart_examples(rows: list[dict], path: Path) -> None:
    """Two validation days. The score uses only information from before the decision."""
    fig, axes = plt.subplots(2, 1, figsize=(11, 7), sharex=False)
    if not rows:
        _save(fig, path)
        return
    by_day: dict[str, list] = {}
    for row in rows:
        by_day.setdefault(row["date"], []).append(row)
    ranked = sorted(by_day, key=lambda day: sum(item.get("movement_025") or 0 for item in by_day[day]))
    chosen = []
    if ranked:
        chosen.append(ranked[0])
    if len(ranked) > 1:
        chosen.append(ranked[-1])
    for ax, day in zip(axes, chosen):
        sample = by_day[day]
        x = np.arange(len(sample))
        ax.plot(x, [item.get("prediction_m4") for item in sample], label="M4 probability")
        ax.plot(x, [item.get("future_max_absolute_excursion") for item in sample], label="future abs excursion")
        ax.set_title(day)
        ax.legend(fontsize=7)
    _save(fig, path)
