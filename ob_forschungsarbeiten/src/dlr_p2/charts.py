"""Static PNG charts for the one-day pilot. Not a dashboard."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def _minute_index(timestamp_ms: np.ndarray, day0_ms: int) -> np.ndarray:
    return ((timestamp_ms - day0_ms) // 1000 // 60).astype(int)


def save_chart_a(path: Path, timestamp_ms, mid, up, down, ratio, buy, sell, day0_ms: int) -> None:
    minute = _minute_index(np.asarray(timestamp_ms), day0_ms)
    n = int(minute.max()) + 1
    x = np.arange(n) / 60.0
    last_mid = np.full(n, np.nan)
    med_up = np.full(n, np.nan)
    med_down = np.full(n, np.nan)
    med_ratio = np.full(n, np.nan)
    sum_buy = np.zeros(n)
    sum_sell = np.zeros(n)
    mid_a = np.asarray(mid, dtype=float)
    up_a = np.asarray(up, dtype=float)
    down_a = np.asarray(down, dtype=float)
    ratio_a = np.asarray(ratio, dtype=float)
    buy_a = np.asarray(buy, dtype=float)
    sell_a = np.asarray(sell, dtype=float)
    for i in range(n):
        mask = minute == i
        vals = mid_a[mask]
        vals = vals[np.isfinite(vals)]
        if len(vals):
            last_mid[i] = vals[-1]
        for dest, src in ((med_up, up_a), (med_down, down_a), (med_ratio, ratio_a)):
            col = src[mask]
            col = col[np.isfinite(col)]
            if len(col):
                dest[i] = float(np.median(col))
        sum_buy[i] = np.nansum(buy_a[mask])
        sum_sell[i] = np.nansum(sell_a[mask])
    fig, axes = plt.subplots(5, 1, figsize=(14, 12), sharex=True)
    axes[0].plot(x, last_mid, color="#1f4e79", lw=0.8)
    axes[0].set_ylabel("Mid")
    axes[1].plot(x, med_up / 1e6, color="#b85c38", lw=0.8)
    axes[1].set_ylabel("+1% Ask\nMio USDT")
    axes[2].plot(x, med_down / 1e6, color="#2f6f4e", lw=0.8)
    axes[2].set_ylabel("−1% Bid\nMio USDT")
    axes[3].plot(x, med_ratio, color="#5c4b8a", lw=0.8)
    axes[3].set_ylabel("Ratio\nBid/Ask")
    axes[4].plot(x, sum_buy / 1e6, color="#2f6f4e", lw=0.7, label="Kauf")
    axes[4].plot(x, sum_sell / 1e6, color="#b85c38", lw=0.7, label="Verkauf")
    axes[4].set_ylabel("Notional\nMio USDT")
    axes[4].legend(loc="upper right", frameon=False)
    axes[4].set_xlabel("Stunde UTC")
    fig.suptitle("DOGEUSDT 2026-11-27 UTC — Minutenaggregation, Rohdaten bleiben 1s")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def save_chart_b(path: Path, rows_by_label: dict[str, dict | None], distances: list[float]) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharex=True, sharey=True)
    for ax, (label, row) in zip(axes.ravel(), rows_by_label.items()):
        ax.set_title(label)
        if row is None or not row.get("book_valid"):
            ax.text(0.5, 0.5, "kein gültiges Buch", ha="center", va="center", transform=ax.transAxes)
            ax.set_xticks(distances)
            continue
        ask = [row[k] for k in row["ask_keys"]]
        bid = [row[k] for k in row["bid_keys"]]
        ax.plot(distances, np.asarray(ask) / 1e6, color="#b85c38", marker="o", label="Ask")
        ax.plot(distances, np.asarray(bid) / 1e6, color="#2f6f4e", marker="o", label="Bid")
        ax.legend(frameon=False)
    for ax in axes[1, :]:
        ax.set_xlabel("Abstand vom Mid in %")
    for ax in axes[:, 0]:
        ax.set_ylabel("Sichtbares Notional, Mio USDT")
    fig.suptitle("Widerstandskurve A, nur Sekunden mit gültigem Buch am Intervallstart")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def save_chart_c(path: Path, windows: list[dict]) -> None:
    fig, axes = plt.subplots(len(windows), 3, figsize=(14, 9), sharex=False)
    if len(windows) == 1:
        axes = np.array([axes])
    for row_i, window in enumerate(windows):
        x = np.asarray(window["minute_frac"])
        axes[row_i, 0].plot(x, window["mid"], color="#1f4e79", lw=0.8)
        axes[row_i, 0].set_ylabel("Mid")
        axes[row_i, 1].plot(x, np.asarray(window["up"]) / 1e6, color="#b85c38", lw=0.7, label="+1% Ask")
        axes[row_i, 1].plot(x, np.asarray(window["down"]) / 1e6, color="#2f6f4e", lw=0.7, label="−1% Bid")
        axes[row_i, 1].legend(frameon=False, fontsize=8)
        axes[row_i, 1].set_ylabel("Mio USDT")
        axes[row_i, 2].plot(x, np.asarray(window["buy"]) / 1e3, color="#2f6f4e", lw=0.7, label="Kauf")
        axes[row_i, 2].plot(x, np.asarray(window["sell"]) / 1e3, color="#b85c38", lw=0.7, label="Verkauf")
        axes[row_i, 2].legend(frameon=False, fontsize=8)
        axes[row_i, 2].set_ylabel("Tsd USDT")
        axes[row_i, 0].set_title(window["title"])
    fig.suptitle("15-Minuten-Fenster zur Inspektion, keine Prognose")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def save_chart_d(path: Path, distances: list[float], bid_pct, ask_pct, both_pct) -> None:
    fig, ax = plt.subplots(figsize=(10, 5))
    x = np.arange(len(distances))
    width = 0.25
    ax.bar(x - width, bid_pct, width, label="Bid", color="#2f6f4e")
    ax.bar(x, ask_pct, width, label="Ask", color="#b85c38")
    ax.bar(x + width, both_pct, width, label="Beide", color="#1f4e79")
    ax.set_xticks(x, [f"{d:g}" for d in distances])
    ax.set_xlabel("Abstand in %")
    ax.set_ylabel("Zeitanteil voller Abdeckung unter gültigen Sekunden")
    ax.set_ylim(0, 100)
    ax.legend(frameon=False)
    ax.set_title("DOGEUSDT 2026-11-27 — Abdeckung der Preisabstände")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
