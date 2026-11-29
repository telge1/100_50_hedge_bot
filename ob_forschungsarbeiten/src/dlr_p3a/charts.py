"""Exploratory charts. Every figure carries the not-validated mark."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from src.dlr_p3a.analyze import BINS, PASSAGES, WINDOWS, on_grid

MARK = "EXPLORATORY_FINGERPRINT_DISCOVERY_NOT_VALIDATED"
FOCUS = (
    "signed", "vol", "delta", "opi", "d010_rel_sell_end", "d100_rel_sell_end",
    "book_bid", "repl_bid_notional", "z000_010_bid_end",
)


def _mark(fig) -> None:
    fig.text(0.01, 0.01, MARK, fontsize=7, color="0.35")


def _arr(values) -> np.ndarray:
    return np.asarray([np.nan if item is None else item for item in values], dtype=float)


def _mask(times, step: int, offset: int) -> np.ndarray:
    return np.asarray([on_grid(int(t), step, offset) for t in times])


def chart_distribution(days: dict, path: Path) -> None:
    fig, axes = plt.subplots(2, 4, figsize=(12, 6), sharey=False)
    for row, (day, pack) in enumerate(days.items()):
        labels = pack["labels"]
        mask = _mask(labels["t"], 900, 900)
        for col, (key, title) in enumerate((
            ("ret_900", "15m return"),
            ("max_up_900", "max up"),
            ("max_down_900", "max down"),
        )):
            values = _arr(labels[key])[mask]
            values = values[np.isfinite(values)]
            if values.size:
                axes[row, col].hist(values, bins=30, color="0.35")
            axes[row, col].set_title(f"{day} {title}")
        names = [name for name, _dist in PASSAGES]
        up = []
        down = []
        for name in names:
            outcome = np.asarray(labels[f"g1s_{name}"])[mask]
            up.append(np.mean(outcome == "UP_FIRST") if outcome.size else 0)
            down.append(np.mean(outcome == "DOWN_FIRST") if outcome.size else 0)
        axes[row, 3].bar(np.arange(len(names)) - 0.15, up, width=0.3, label="up first")
        axes[row, 3].bar(np.arange(len(names)) + 0.15, down, width=0.3, label="down first")
        axes[row, 3].set_xticks(range(len(names)), names, rotation=45)
        axes[row, 3].set_title(f"{day} first passage")
        axes[row, 3].legend(fontsize=7)
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def chart_paths(days: dict, path: Path) -> None:
    fields = ("buy", "sell", "delta", "signed", "bid", "ask", "rel_sell", "book_bid", "repl_notional")
    fig, axes = plt.subplots(3, 3, figsize=(12, 8), sharex=True)
    centers = [-(left + right) / 2 / 60 for left, right in BINS]
    for ax, field in zip(axes.ravel(), fields):
        for day, pack in days.items():
            outcome = np.asarray(pack["labels"]["g1s_025"])
            for name, style in (("UP_FIRST", "-"), ("DOWN_FIRST", "--"), ("RANGE_NO_TARGET", ":")):
                chosen = outcome == name
                ys = []
                for left, right in BINS:
                    values = _arr(pack["features"][f"bin_{left}_{right}_{field}"])[chosen]
                    ys.append(np.nanmedian(values) if np.isfinite(values).any() else np.nan)
                ax.plot(centers, ys, style, label=f"{day[-2:]} {name[:4]}")
        ax.set_title(field)
        ax.axvline(0, color="0.8", lw=0.5)
    axes[0, 0].legend(fontsize=6)
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def chart_continuation(days: dict, path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for ax, day in zip(axes, days):
        pack = days[day]
        direction = np.asarray(pack["features"]["prior_dir"])
        outcome = np.asarray(pack["labels"]["g1s_025"])
        mask = _mask(pack["labels"]["t"], 900, 900)
        cells = (
            ("up then up", (direction == "up") & (outcome == "UP_FIRST")),
            ("up then down", (direction == "up") & (outcome == "DOWN_FIRST")),
            ("down then down", (direction == "down") & (outcome == "DOWN_FIRST")),
            ("down then up", (direction == "down") & (outcome == "UP_FIRST")),
        )
        values = _arr(pack["features"]["w300_delta"])
        meds = []
        ns = []
        for _name, cell in cells:
            chosen = values[mask & cell]
            meds.append(np.nanmedian(chosen) if np.isfinite(chosen).any() else np.nan)
            ns.append(int(np.isfinite(chosen).sum()))
        ax.bar(range(4), meds, color="0.4")
        ax.set_xticks(range(4), [f"{name}\nn={n}" for (name, _c), n in zip(cells, ns)], fontsize=7)
        ax.set_title(f"{day} 5m delta")
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def _effect_lookup(rows: list[dict], feature: str, day: str, comparison: str) -> float:
    for row in rows:
        if row["feature"] == feature and row["day"] == day and row["comparison"] == comparison and row["grid"] == "nonoverlap_900":
            return row["cohens_d"] if row["cohens_d"] is not None else np.nan
    return np.nan


def chart_effects(rows: list[dict], path: Path) -> None:
    names = [f"w{width}_{field}" for width in WINDOWS for field in FOCUS]
    days = ("2026-11-26", "2026-11-27")
    grid = np.full((len(names), len(days)), np.nan)
    for i, name in enumerate(names):
        for j, day in enumerate(days):
            grid[i, j] = _effect_lookup(rows, name, day, "UP_VERSUS_DOWN")
    fig, ax = plt.subplots(figsize=(6, 10))
    image = ax.imshow(grid, aspect="auto", cmap="coolwarm", vmin=-1, vmax=1)
    ax.set_yticks(range(len(names)), names, fontsize=6)
    ax.set_xticks(range(2), days)
    ax.set_title("Cohen d, up first versus down first")
    fig.colorbar(image, ax=ax, fraction=0.03)
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def chart_families(rows: list[dict], path: Path) -> None:
    families = sorted({row["family"] for row in rows})
    fig, ax = plt.subplots(figsize=(10, 4))
    x = np.arange(len(families))
    for offset, (day, comp) in enumerate((
        ("2026-11-26", "UP_VERSUS_DOWN"),
        ("2026-11-27", "UP_VERSUS_DOWN"),
        ("2026-11-26", "MOVE_VERSUS_RANGE"),
        ("2026-11-27", "MOVE_VERSUS_RANGE"),
    )):
        ys = []
        for family in families:
            vals = [
                abs(row["cohens_d"]) for row in rows
                if row["family"] == family and row["day"] == day and row["comparison"] == comp
                and row["grid"] == "nonoverlap_900" and row["cohens_d"] is not None
            ]
            ys.append(float(np.median(vals)) if vals else np.nan)
        ax.bar(x + offset * 0.2, ys, width=0.2, label=f"{day[-2:]} {comp[:6]}")
    ax.set_xticks(x + 0.3, families, rotation=30, fontsize=7)
    ax.legend(fontsize=7)
    ax.set_title("Median absolute Cohen d by family")
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def chart_windows(rows: list[dict], path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4))
    for field in ("signed", "delta", "d100_rel_sell_end", "book_bid", "repl_bid_notional"):
        ys = []
        for width in WINDOWS:
            vals = [
                row["cohens_d"] for row in rows
                if row["feature"] == f"w{width}_{field}" and row["comparison"] == "UP_VERSUS_DOWN" and row["grid"] == "nonoverlap_900" and row["cohens_d"] is not None
            ]
            ys.append(float(np.median(vals)) if vals else np.nan)
        ax.plot(WINDOWS, ys, marker="o", label=field)
    ax.axhline(0, color="0.7", lw=0.5)
    ax.legend(fontsize=7)
    ax.set_title("Direction effect by observation window")
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def chart_resolution(rows: list[dict], example: dict, path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    labels = [row["distance"] for row in rows if row["day"] == "2026-11-27" and row["grid"] == "nonoverlap_900"]
    missed = [row["event_touch_missed_by_1s"] for row in rows if row["day"] == "2026-11-27" and row["grid"] == "nonoverlap_900"]
    changed = [row["class_changed_1s_vs_event"] for row in rows if row["day"] == "2026-11-27" and row["grid"] == "nonoverlap_900"]
    axes[0].bar(np.arange(len(labels)) - 0.15, missed, width=0.3, label="1s missed a touch")
    axes[0].bar(np.arange(len(labels)) + 0.15, changed, width=0.3, label="class changed")
    axes[0].set_xticks(range(len(labels)), labels)
    axes[0].legend(fontsize=7)
    axes[0].set_title("2026-11-27 non-overlapping")
    if example:
        axes[1].step(example["event_ms"], example["event_mid"], where="post", label="event mid")
        axes[1].plot(example["second_ms"], example["second_mid"], "o", label="1s mid")
        axes[1].axhline(example["upper"], color="0.4", ls="--", lw=0.7)
        axes[1].axhline(example["lower"], color="0.4", ls="--", lw=0.7)
        axes[1].legend(fontsize=7)
        axes[1].set_title(example["title"])
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def chart_replenishment(days: dict, path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for day, pack in days.items():
        values = _arr(pack["features"]["w300_repl_bid_notional"])
        axes[0].hist(values[np.isfinite(values)], bins=30, histtype="step", label=day)
        outcome = np.asarray(pack["labels"]["g1s_025"])
        mask = _mask(pack["labels"]["t"], 900, 900)
        meds = []
        for name in ("UP_FIRST", "DOWN_FIRST", "RANGE_NO_TARGET"):
            chosen = values[mask & (outcome == name)]
            meds.append(np.nanmedian(chosen) if np.isfinite(chosen).any() else np.nan)
        axes[1].plot(meds, marker="o", label=day)
    axes[0].set_title("5m bid replenishment notional")
    axes[0].legend(fontsize=7)
    axes[1].set_xticks(range(3), ("up", "down", "range"))
    axes[1].set_title("Median by 15m group")
    axes[1].legend(fontsize=7)
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def chart_matched(rows: list[dict], path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4))
    names = [row["feature"] for row in rows]
    if not names:
        ax.text(0.5, 0.5, "no matched contrast", ha="center")
    else:
        ax.bar(range(len(names)), [row["matched_median_diff"] if row["matched_median_diff"] is not None else 0 for row in rows], color="0.4")
        ax.set_xticks(range(len(names)), names, rotation=30, fontsize=7)
    ax.axhline(0, color="0.7", lw=0.5)
    ax.set_title("Matched up-versus-down median difference")
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def chart_days(rows: list[dict], path: Path) -> None:
    names = [f"w300_{field}" for field in FOCUS]
    xs, ys, labels = [], [], []
    for name in names:
        xs.append(_effect_lookup(rows, name, "2026-11-26", "UP_VERSUS_DOWN"))
        ys.append(_effect_lookup(rows, name, "2026-11-27", "UP_VERSUS_DOWN"))
        labels.append(name.replace("w300_", ""))
    fig, ax = plt.subplots(figsize=(6, 6))
    ax.scatter(xs, ys)
    for x, y, label in zip(xs, ys, labels):
        ax.annotate(label, (x, y), fontsize=6)
    ax.axhline(0, color="0.7", lw=0.5)
    ax.axvline(0, color="0.7", lw=0.5)
    ax.set_xlabel("2026-11-26 Cohen d")
    ax.set_ylabel("2026-11-27 Cohen d")
    ax.set_title("Same feature, two days")
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def chart_examples(examples: list[dict], path: Path) -> None:
    fig, axes = plt.subplots(3, 2, figsize=(11, 8), sharex=False)
    for ax, example in zip(axes.ravel(), examples):
        mid = example["mid"]
        t = example["t"]
        xs = np.arange(len(mid)) - 900
        ax.plot(xs, mid, color="0.2")
        ax.axvline(0, color="0.5", lw=0.8)
        ax.set_title(example["title"], fontsize=8)
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
