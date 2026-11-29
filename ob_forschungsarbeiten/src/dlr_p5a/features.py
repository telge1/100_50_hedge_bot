"""Candle-based M1 analogue features at P4 decision seconds T."""

from __future__ import annotations

import numpy as np

from src.dlr_p3.measure import pct_change
from src.dlr_p5a.candles import DayCandles

TAGS = {300: "5m", 900: "15m"}


def _index_map(open_sec: np.ndarray) -> dict[int, int]:
    return {int(sec): i for i, sec in enumerate(open_sec)}


def last_closed_open(open_sec: np.ndarray, t: int) -> int | None:
    """Latest bar with open_time + 60 <= t."""
    if open_sec.size == 0:
        return None
    latest = int(open_sec[open_sec + 60 <= t].max()) if np.any(open_sec + 60 <= t) else None
    return latest


def close_at(bars: DayCandles, index: dict[int, int], t: int) -> float | None:
    op = last_closed_open(bars.open_sec(), t)
    if op is None or op not in index:
        return None
    px = float(bars.close[index[op]])
    return px if np.isfinite(px) and px > 0 else None


def feature_row(bars: DayCandles, t: int) -> dict:
    open_sec = bars.open_sec()
    index = _index_map(open_sec)
    row: dict = {"t": int(t)}
    for width, tag in TAGS.items():
        usable = [s for s in open_sec if int(s) + 60 <= t and int(s) >= t - width]
        highs = [bars.high[index[int(s)]] for s in usable]
        lows = [bars.low[index[int(s)]] for s in usable]
        closes = [bars.close[index[int(s)]] for s in usable]
        if not usable or not highs or not lows:
            row[f"candle_price_range_{tag}"] = None
            row[f"candle_realized_volatility_{tag}"] = None
        else:
            hi = max(highs)
            lo = min(lows)
            row[f"candle_price_range_{tag}"] = None if lo <= 0 else (hi / lo - 1.0) * 100.0
            if len(closes) > 1 and all(c > 0 for c in closes):
                logs = np.diff(np.log(np.asarray(closes, dtype=float)))
                row[f"candle_realized_volatility_{tag}"] = float(np.std(logs, ddof=1)) if logs.size > 1 else None
            else:
                row[f"candle_realized_volatility_{tag}"] = None
        later = close_at(bars, index, t)
        earlier = close_at(bars, index, t - width)
        signed = pct_change(later, earlier)
        row[f"candle_absolute_return_{tag}"] = None if signed is None else abs(signed)
    return row


def mid_to_candle_name(mid_name: str) -> str:
    return mid_name.replace("previous_price_range", "candle_price_range").replace(
        "realized_volatility", "candle_realized_volatility"
    ).replace("absolute_price_return", "candle_absolute_return")