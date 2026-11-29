"""Future movement labels. The touch rule is the P3A scanner."""

from __future__ import annotations

import numpy as np

from src.dlr_p3a.analyze import _at, _carry, _path_labels, scan_distances

DISTANCES = {"010": 0.001, "020": 0.002, "025": 0.0025, "050": 0.005, "075": 0.0075, "100": 0.01}


def movement_from_outcome(outcome: str) -> int | None:
    if outcome == "DATA_INCOMPLETE":
        return None
    if outcome == "RANGE_NO_TARGET":
        return 0
    if outcome in ("UP_FIRST", "DOWN_FIRST", "AMBIGUOUS"):
        return 1
    return None


def describe(times: np.ndarray, prices: np.ndarray, reference: float, distance: float, end_time: int) -> dict:
    """One distance. The outcome matches scan_distances. Touch time is the first breach."""
    found = scan_distances(times, prices, reference, (distance,), end_time)[0]
    touch = None
    if reference is not None and np.isfinite(reference) and reference > 0:
        upper = reference * (1.0 + distance)
        lower = reference * (1.0 - distance)
        for stamp, price in zip(times, prices):
            stamp = int(stamp)
            if stamp > end_time:
                break
            if not np.isfinite(price):
                break
            if price >= upper or price <= lower:
                touch = stamp
                break
    if found["outcome"] in ("RANGE_NO_TARGET", "DATA_INCOMPLETE"):
        touch = None
    return {"outcome": found["outcome"], "reversal": found["reversal"], "touch": touch}


def _event_path(series: dict, start: int, end: int):
    ref = _at(series["mid"], start)
    hold = _at(series["mid"], end)
    ms = series["event_ms"]
    left = int(np.searchsorted(ms, start * 1000, side="right"))
    right = int(np.searchsorted(ms, end * 1000, side="right"))
    times, prices = _carry(ms[left:right], series["event_mid"][left:right], end * 1000, hold)
    return times, prices, ref


def _trade_path(trades: dict, series: dict, start: int, end: int):
    from src.dlr_p3a.analyze import _gap

    if _gap(trades["gaps"], start * 1000, end * 1000) or trades["trade_ms"].size == 0:
        return np.asarray([]), np.asarray([]), None
    ms = trades["trade_ms"]
    px = trades["trade_px"]
    ref_i = int(np.searchsorted(ms, start * 1000, side="right")) - 1
    trade_ref = None if ref_i < 0 or start * 1000 - int(ms[ref_i]) > 60_000 else float(px[ref_i])
    left = ref_i + 1
    right = int(np.searchsorted(ms, end * 1000, side="right"))
    hold = trade_ref if _at(series["mid"], end) is not None else None
    times, prices = _carry(ms[left:right], px[left:right], end * 1000, hold)
    return times, prices, trade_ref


def label_row(series: dict, trades: dict, t: int) -> dict:
    """Primary labels use the event mid, delay 5 seconds and a 15-minute horizon."""
    row: dict = {"t": int(t)}
    start = t + 5
    end = start + 900
    ref = _at(series["mid"], start)
    row["reference_price"] = ref
    times, prices, event_ref = _event_path(series, start, end)
    for name, distance in DISTANCES.items():
        found = describe(times, prices, event_ref if event_ref is not None else np.nan, distance, end * 1000)
        row[f"direction_{name}"] = found["outcome"]
        row[f"movement_{name}"] = movement_from_outcome(found["outcome"])
        if name in ("025", "050"):
            row[f"time_to_first_{name}"] = None if found["touch"] is None else (found["touch"] - start * 1000) / 1000.0
    path = _path_labels(series["mid"], t)
    row["future_return_15m"] = path["ret_900"]
    row["future_max_upward_excursion_15m"] = path["max_up_900"]
    row["future_max_downward_excursion_15m"] = path["max_down_900"]
    up = path["max_up_900"]
    down = path["max_down_900"]
    row["future_max_absolute_excursion_15m"] = None if up is None or down is None else max(up, abs(down))
    row["future_price_range_15m"] = path["range_900"]
    row["future_realized_volatility_15m"] = path["vol_900"]
    for delay in (0, 30):
        d_start = t + delay
        d_end = d_start + 900
        d_times, d_prices, d_ref = _event_path(series, d_start, d_end)
        found = describe(d_times, d_prices, d_ref if d_ref is not None else np.nan, 0.0025, d_end * 1000)
        row[f"movement_025_delay_{delay}"] = movement_from_outcome(found["outcome"])
    for horizon, key in ((300, "h300"), (600, "h600"), (1800, "h1800")):
        h_end = start + horizon
        h_times, h_prices, h_ref = _event_path(series, start, h_end)
        found = describe(h_times, h_prices, h_ref if h_ref is not None else np.nan, 0.0025, h_end * 1000)
        row[f"movement_025_{key}"] = movement_from_outcome(found["outcome"])
    second_times = np.arange(start, end + 1)
    second = describe(second_times, series["mid"][start:end + 1], ref if ref is not None else np.nan, 0.0025, end)
    trade_times, trade_prices, trade_ref = _trade_path(trades, series, start, end)
    trade = describe(trade_times, trade_prices, trade_ref if trade_ref is not None else np.nan, 0.0025, end * 1000)
    row["direction_025_second"] = second["outcome"]
    row["direction_025_trade"] = trade["outcome"]
    row["movement_025_second"] = movement_from_outcome(second["outcome"])
    row["movement_025_trade"] = movement_from_outcome(trade["outcome"])
    row["data_quality_status"] = "OK" if row["movement_025"] is not None else "DATA_INCOMPLETE"
    return row


def crosses_midnight(t: int, delay: int, horizon: int, day_seconds: int = 86400) -> bool:
    return t < 900 or t + delay + horizon >= day_seconds


def primary_grid(t: int) -> bool:
    return t >= 900 and (t - 900) % 900 == 0
