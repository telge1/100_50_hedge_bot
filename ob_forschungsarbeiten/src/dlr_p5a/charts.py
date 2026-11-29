"""DLR-P5A research PNG outputs."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

MARK = "DLR_P5A_CANDLE_RESEARCH_NOT_A_TRADING_RULE"


def _mark(fig) -> None:
    fig.text(0.01, 0.01, MARK, fontsize=7, color="0.35")


def _save(fig, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def chart_feature_scatter(rows: list[dict], path: Path) -> None:
    if not rows:
        return
    names = sorted({row["feature"] for row in rows})
    ncol = min(3, len(names))
    nrow = int(np.ceil(len(names) / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(4 * ncol, 3.2 * nrow))
    axes = np.atleast_1d(axes).ravel()
    for ax, name in zip(axes, names):
        chunk = [row for row in rows if row["feature"] == name]
        x = [row["original"] for row in chunk]
        y = [row["candle"] for row in chunk]
        ax.scatter(x, y, s=6, alpha=0.35)
        ax.set_title(name.replace("candle_", "").replace("previous_", ""), fontsize=8)
        ax.set_xlabel("mid")
        ax.set_ylabel("candle")
    for ax in axes[len(names) :]:
        ax.axis("off")
    _save(fig, path)


def chart_brier(metrics: list[dict], path: Path) -> None:
    rows = [row for row in metrics if row.get("brier_score") is not None]
    if not rows:
        return
    fig, ax = plt.subplots(figsize=(10, 4))
    models = [row["model"] for row in rows]
    scores = [row["brier_score"] for row in rows]
    x = np.arange(len(models))
    ax.bar(x, scores, color="0.35")
    ax.set_xticks(x, models, rotation=45, ha="right", fontsize=8)
    ax.set_ylabel("Brier")
    ax.set_title("Model comparison (common sample)")
    _save(fig, path)


def chart_scores(times: list[str], series: dict[str, list[float]], path: Path) -> None:
    fig, ax = plt.subplots(figsize=(11, 3))
    x = np.arange(len(times))
    for name, vals in series.items():
        ax.plot(x, vals, label=name, alpha=0.8)
    ax.set_xticks(x[:: max(1, len(x) // 12)], [times[i] for i in range(0, len(times), max(1, len(x) // 12))], rotation=45, fontsize=7)
    ax.legend(fontsize=7)
    ax.set_title("Market activity scores")
    _save(fig, path)


def chart_daily(daily: list[dict], path: Path) -> None:
    if not daily:
        return
    fig, ax = plt.subplots(figsize=(10, 4))
    days = [row["day"][5:] for row in daily]
    x = np.arange(len(days))
    ax.plot(x, [row["brier_m1_mid"] for row in daily], label="M1-MID", marker="o")
    ax.plot(x, [row["brier_m1_candle_cal"] for row in daily], label="M1-CANDLE-CAL", marker="o")
    ax.set_xticks(x[::2], days[::2], rotation=45, fontsize=7)
    ax.legend()
    _save(fig, path)


def chart_confusion(matrix: np.ndarray, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(4, 4))
    im = ax.imshow(matrix, cmap="Blues")
    labels = ["LOW", "NORMAL", "HIGH"]
    ax.set_xticks(range(3), labels)
    ax.set_yticks(range(3), labels)
    ax.set_xlabel("Candle")
    ax.set_ylabel("MID")
    for i in range(3):
        for j in range(3):
            ax.text(j, i, int(matrix[i, j]), ha="center", va="center", fontsize=9)
    fig.colorbar(im, ax=ax, fraction=0.046)
    _save(fig, path)