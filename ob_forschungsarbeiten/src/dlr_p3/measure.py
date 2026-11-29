"""Pure market-state measures. No day arrays and no future labels inside the features."""

from __future__ import annotations

import numpy as np

TICK = 0.00001
FLAT_TICKS = 2
MIN_NOTIONAL = 1000.0
CALIBRATION_MIN = 60
PASSAGE = ("UPPER_FIRST", "LOWER_FIRST", "NEITHER_REACHED", "AMBIGUOUS", "DATA_INCOMPLETE")


def window(values: np.ndarray, t: int, width: int) -> np.ndarray:
    """Half-open observation [t-width, t). Index t itself is excluded."""
    if width <= 0 or t - width < 0 or t > values.shape[0]:
        raise IndexError("observation window is outside the series")
    return values[t - width : t]


def pct_change(later: float, earlier: float) -> float | None:
    if later is None or earlier is None:
        return None
    if not np.isfinite(later) or not np.isfinite(earlier) or earlier <= 0 or later <= 0:
        return None
    return (later / earlier - 1.0) * 100.0


def price_direction(later: float, earlier: float) -> str | None:
    if later is None or earlier is None or not np.isfinite(later) or not np.isfinite(earlier):
        return None
    if abs(later - earlier) <= FLAT_TICKS * TICK:
        return "flat"
    return "up" if later > earlier else "down"


def coverage_sum(segment: np.ndarray) -> tuple[float | None, float]:
    """Missing seconds stay missing. They are not added as zero."""
    finite = np.isfinite(segment)
    cover = float(finite.mean()) if segment.size else 0.0
    if segment.size == 0 or not finite.all():
        return None, cover
    return float(segment.sum()), cover


def finite_stats(segment: np.ndarray) -> dict:
    finite = segment[np.isfinite(segment)]
    cover = float(np.isfinite(segment).mean()) if segment.size else 0.0
    if finite.size == 0:
        return {"mean": None, "median": None, "min": None, "max": None, "coverage": cover}
    return {
        "mean": float(finite.mean()),
        "median": float(np.median(finite)),
        "min": float(finite.min()),
        "max": float(finite.max()),
        "coverage": cover,
    }


def relative_pressure(notional: float | None, resistance: float | None) -> float | None:
    if notional is None or resistance is None:
        return None
    if not np.isfinite(notional) or not np.isfinite(resistance) or resistance <= 0:
        return None
    return float(notional / resistance)


def directional_impact(price_return: float | None) -> tuple[float | None, float | None]:
    if price_return is None or not np.isfinite(price_return):
        return None, None
    return max(price_return, 0.0), max(-price_return, 0.0)


def impact_efficiency(impact: float | None, notional: float | None) -> float | None:
    """Impact per million USDT. Small notionals are invalid, not inflated."""
    if impact is None or notional is None:
        return None
    if not np.isfinite(impact) or not np.isfinite(notional) or notional < MIN_NOTIONAL:
        return None
    return float(impact / (notional / 1_000_000.0))


def normalized_impact(impact: float | None, pressure: float | None) -> float | None:
    if impact is None or pressure is None:
        return None
    if not np.isfinite(impact) or not np.isfinite(pressure) or pressure <= 0:
        return None
    return float(impact / pressure)


def bucket(past: list[float], value: float | None) -> str:
    if value is None or not np.isfinite(value) or len(past) < CALIBRATION_MIN:
        return "INSUFFICIENT_CALIBRATION_HISTORY"
    p25, p75, p95 = np.quantile(np.asarray(past, dtype=float), [0.25, 0.75, 0.95])
    if value <= p25:
        return "LOW"
    if value < p75:
        return "NORMAL"
    if value < p95:
        return "HIGH"
    return "EXTREME"


def is_high(label: str) -> bool:
    return label in ("HIGH", "EXTREME")


def first_passage(times: np.ndarray, prices: np.ndarray, reference: float, distance: float, end_time: int) -> dict:
    """First touch of a fixed target. Same timestamp on both sides is AMBIGUOUS."""
    if reference is None or not np.isfinite(reference) or reference <= 0 or distance <= 0:
        return {"outcome": "DATA_INCOMPLETE", "touch_time": None, "upper": None, "lower": None}
    upper = reference * (1.0 + distance)
    lower = reference * (1.0 - distance)
    up_at = None
    down_at = None
    seen_end = False
    for stamp, price in zip(times, prices):
        stamp = int(stamp)
        if stamp > end_time:
            break
        if not np.isfinite(price):
            return {"outcome": "DATA_INCOMPLETE", "touch_time": None, "upper": upper, "lower": lower}
        seen_end = stamp == end_time or seen_end
        if up_at is None and price >= upper:
            up_at = stamp
        if down_at is None and price <= lower:
            down_at = stamp
        if up_at is not None and down_at is not None:
            break
    if up_at is None and down_at is None:
        reached = times.size > 0 and int(times[-1]) >= end_time
        outcome = "NEITHER_REACHED" if reached else "DATA_INCOMPLETE"
        return {"outcome": outcome, "touch_time": None, "upper": upper, "lower": lower}
    if up_at is not None and down_at is not None and up_at == down_at:
        return {"outcome": "AMBIGUOUS", "touch_time": up_at, "upper": upper, "lower": lower}
    if down_at is None or (up_at is not None and up_at < down_at):
        return {"outcome": "UPPER_FIRST", "touch_time": up_at, "upper": upper, "lower": lower}
    return {"outcome": "LOWER_FIRST", "touch_time": down_at, "upper": upper, "lower": lower}


def passage_counts(outcomes: list[str]) -> dict:
    keys = {name: 0 for name in PASSAGE}
    for outcome in outcomes:
        keys[outcome] = keys.get(outcome, 0) + 1
    scored = keys["UPPER_FIRST"] + keys["LOWER_FIRST"] + keys["NEITHER_REACHED"]
    def rate(count: int) -> float | None:
        return None if scored == 0 else count / scored
    return {
        "valid_sample_count": scored,
        "invalid_sample_count": keys["AMBIGUOUS"] + keys["DATA_INCOMPLETE"],
        "upper_first_count": keys["UPPER_FIRST"],
        "lower_first_count": keys["LOWER_FIRST"],
        "neither_count": keys["NEITHER_REACHED"],
        "ambiguous_count": keys["AMBIGUOUS"],
        "data_incomplete_count": keys["DATA_INCOMPLETE"],
        "upper_first_probability": rate(keys["UPPER_FIRST"]),
        "lower_first_probability": rate(keys["LOWER_FIRST"]),
        "neither_probability": rate(keys["NEITHER_REACHED"]),
    }


def hypothesis_flags(features: dict) -> dict:
    """State flags from features only. Future returns are not an input."""
    def classified(label: str | None, kind: str) -> bool | None:
        if not label or label == "INSUFFICIENT_CALIBRATION_HISTORY":
            return None
        if kind == "high":
            return label in ("HIGH", "EXTREME")
        return label == "LOW"

    down = True if features.get("prior_dir") == "down" else False if features.get("prior_dir") in ("up", "flat") else None
    up = True if features.get("prior_dir") == "up" else False if features.get("prior_dir") in ("down", "flat") else None
    sell_high = classified(features.get("bucket_rel_sell"), "high")
    buy_high = classified(features.get("bucket_rel_buy"), "high")
    down_low = classified(features.get("bucket_down_impact"), "low")
    up_low = classified(features.get("bucket_up_impact"), "low")
    sell_eff_high = classified(features.get("bucket_sell_eff"), "high")
    buy_eff_high = classified(features.get("bucket_buy_eff"), "high")

    def need(*parts: bool | None) -> bool | None:
        if any(part is None for part in parts):
            return None
        return all(bool(part) for part in parts)

    sell_fades = features.get("sell_half_fades")
    buy_fades = features.get("buy_half_fades")
    down_fades = features.get("down_impact_half_fades")
    up_fades = features.get("up_impact_half_fades")
    sell_eff_fades = features.get("sell_eff_half_fades")
    buy_eff_fades = features.get("buy_eff_half_fades")
    bid_up = features.get("bid_resistance_up")
    ask_up = features.get("ask_resistance_up")
    bid_down = features.get("bid_resistance_down")
    ask_down = features.get("ask_resistance_down")
    bid_refill = features.get("bid_replenishment")
    ask_refill = features.get("ask_replenishment")
    ask_book_neg = features.get("ask_book_negative")
    bid_book_neg = features.get("bid_book_negative")

    h1a = need(down, sell_high)
    h1b = need(h1a, down_low)
    h2a = need(up, buy_high)
    h2b = need(h2a, up_low)
    h3a = need(down, sell_fades)
    h3b = need(h3a, down_fades)
    h4a = need(up, buy_fades)
    h4b = need(h4a, up_fades)
    h5a = need(up, buy_high)
    h5b = need(h5a, buy_eff_high)
    h6a = need(down, sell_high)
    h6b = need(h6a, sell_eff_high)
    return {
        "H1-A": h1a,
        "H1-B": h1b,
        "H1-C": need(h1b, bid_refill),
        "H1-D": need(h1b, ask_down),
        "H2-A": h2a,
        "H2-B": h2b,
        "H2-C": need(h2b, ask_refill),
        "H2-D": need(h2b, bid_down),
        "H3-A": h3a,
        "H3-B": h3b,
        "H3-C": need(h3b, sell_eff_fades),
        "H3-D": need(h3b, bid_up),
        "H4-A": h4a,
        "H4-B": h4b,
        "H4-C": need(h4b, buy_eff_fades),
        "H4-D": need(h4b, ask_up),
        "H5-A": h5a,
        "H5-B": h5b,
        "H5-C": need(h5b, ask_down),
        "H5-D": need(h5b, ask_book_neg),
        "H6-A": h6a,
        "H6-B": h6b,
        "H6-C": need(h6b, bid_down),
        "H6-D": need(h6b, bid_book_neg),
    }
