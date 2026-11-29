"""Decision rows, causal labels, and the pre-specified status rule."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction

import numpy as np

from src.dlr_p2.conventions import PRICE_SCALE_INT
from src.dlr_p2b.decomposition import decompose_side, limits, prepare_side
from src.dlr_p3.measure import (
    bucket,
    coverage_sum,
    directional_impact,
    finite_stats,
    first_passage,
    hypothesis_flags,
    impact_efficiency,
    normalized_impact,
    passage_counts,
    pct_change,
    price_direction,
    relative_pressure,
)
from src.dlr_p3.series import DIST_KEYS, N

ONE = Fraction(1, 100)
PRIMARY_W = 300
PRIMARY_D = 5
PRIMARY_H = 900
DISTANCES = (0.0025, 0.005, 0.01)
DELAYS = (0, 1, 5, 10, 30)
HORIZONS = (300, 600, 900, 1800)
CONTEXT = {
    "H1-A": "down", "H1-B": "down", "H1-C": "down", "H1-D": "down",
    "H2-A": "up", "H2-B": "up", "H2-C": "up", "H2-D": "up",
    "H3-A": "down", "H3-B": "down", "H3-C": "down", "H3-D": "down",
    "H4-A": "up", "H4-B": "up", "H4-C": "up", "H4-D": "up",
    "H5-A": "up", "H5-B": "up", "H5-C": "up", "H5-D": "up",
    "H6-A": "down", "H6-B": "down", "H6-C": "down", "H6-D": "down",
}
EXPECT = {name: "upper" if name.startswith(("H1", "H3", "H5")) else "lower" for name in CONTEXT}


def _opi(price_return: float | None, buy: float | None, sell: float | None) -> dict:
    if price_return is None or buy is None or sell is None:
        return {"opi_total": None, "opi_delta": None, "quality_total": "missing", "quality_delta": "missing"}
    from research_charts.orderflow_price_impact_v1 import compute_opi_metrics

    total = buy + sell
    delta = buy - sell
    raw = compute_opi_metrics(
        price_change_pct=Decimal(str(price_return)),
        buy_usdt=Decimal(str(buy)),
        sell_usdt=Decimal(str(sell)),
        delta_usdt=Decimal(str(delta)),
        total_usdt=Decimal(str(total)),
    )
    def num(text):
        return None if text is None else float(text)
    return {
        "opi_total": num(raw["opi_total"]),
        "opi_delta": num(raw["opi_delta"]),
        "quality_total": raw["quality_total"],
        "quality_delta": raw["quality_delta"],
    }


def _gap(gaps: list[tuple[int, int]], start_s: int, end_s: int) -> bool:
    left = start_s * 1000
    right = end_s * 1000
    return any(g1 > left and g0 < right for g0, g1 in gaps)


def _fixed_book(snaps: list, t: int, width: int) -> tuple[float | None, float | None]:
    if t % 30 or width % 30 or t - width < 0:
        return None, None
    old = snaps[(t - width) // 30]
    new = snaps[t // 30]
    if old is None or new is None:
        return None, None
    old_bids = dict(zip(old["bp"].tolist(), old["bq"].tolist()))
    old_asks = dict(zip(old["ap"].tolist(), old["aq"].tolist()))
    new_bids = dict(zip(new["bp"].tolist(), new["bq"].tolist()))
    new_asks = dict(zip(new["ap"].tolist(), new["aq"].tolist()))
    ask_lim, bid_lim = limits(old["mid_twice"], ONE)
    out = []
    for is_bid, old_levels, new_levels, limit in (
        (True, old_bids, new_bids, bid_lim),
        (False, old_asks, new_asks, ask_lim),
    ):
        part = decompose_side(
            prepare_side(old_levels, bid=is_bid),
            prepare_side(new_levels, bid=is_bid),
            limit,
            limit,
            bid=is_bid,
        )
        out.append(part["book_change"] / PRICE_SCALE_INT if part["complete"] else None)
    return out[1], out[0]


def _future(mid: np.ndarray, start: int, horizon: int, distance: float) -> dict:
    end = start + horizon
    if start < 0 or end >= mid.size:
        return {"outcome": "DATA_INCOMPLETE", "return_pct": None, "up": None, "down": None, "touch": None, "vol": None, "range": None}
    path = mid[start : end + 1]
    if not np.isfinite(path).all() or path[0] <= 0:
        return {"outcome": "DATA_INCOMPLETE", "return_pct": None, "up": None, "down": None, "touch": None, "vol": None, "range": None}
    reference = float(path[0])
    times = np.arange(start, end + 1)
    found = first_passage(times, path, reference, distance, end)
    logs = np.diff(np.log(path))
    return {
        "outcome": found["outcome"],
        "return_pct": pct_change(float(path[-1]), reference),
        "up": (float(path.max()) / reference - 1.0) * 100.0,
        "down": (float(path.min()) / reference - 1.0) * 100.0,
        "touch": found["touch_time"],
        "upper": found["upper"],
        "lower": found["lower"],
        "vol": float(np.std(logs, ddof=1)) if logs.size > 1 else None,
        "range": (float(path.max()) / float(path.min()) - 1.0) * 100.0,
        "reference": reference,
    }


def build_rows(day: str, day0: datetime, series: dict, trades: dict) -> list[dict]:
    mid = series["mid"]
    resistance = series["resistance"]
    buy = trades["buy"]
    sell = trades["sell"]
    gaps = trades["gaps"]
    rows = []
    past = {name: [] for name in ("rel_sell", "rel_buy", "down_impact", "up_impact", "sell_eff", "buy_eff")}
    dist_100 = DIST_KEYS.index("100")
    for t in range(PRIMARY_W, N - DELAYS[-1] - HORIZONS[-1], 60):
        trade_bad = _gap(gaps, t - PRIMARY_W, t)
        buy_sum, _ = coverage_sum(buy[t - PRIMARY_W : t])
        sell_sum, _ = coverage_sum(sell[t - PRIMARY_W : t])
        if trade_bad:
            buy_sum = sell_sum = None
        total = None if buy_sum is None or sell_sum is None else buy_sum + sell_sum
        delta = None if buy_sum is None or sell_sum is None else buy_sum - sell_sum
        imbalance = None if total in (None, 0) else delta / total
        price_return = pct_change(float(mid[t]) if np.isfinite(mid[t]) else np.nan, float(mid[t - PRIMARY_W]) if np.isfinite(mid[t - PRIMARY_W]) else np.nan)
        up_impact, down_impact = directional_impact(price_return)
        bid_start = resistance[t - PRIMARY_W, dist_100, 1]
        ask_start = resistance[t - PRIMARY_W, dist_100, 0]
        bid_end = resistance[t, dist_100, 1]
        ask_end = resistance[t, dist_100, 0]
        bid_start = float(bid_start) if np.isfinite(bid_start) else None
        ask_start = float(ask_start) if np.isfinite(ask_start) else None
        bid_end = float(bid_end) if np.isfinite(bid_end) else None
        ask_end = float(ask_end) if np.isfinite(ask_end) else None
        rel_sell = relative_pressure(sell_sum, bid_start)
        rel_buy = relative_pressure(buy_sum, ask_start)
        sell_eff = impact_efficiency(down_impact, sell_sum)
        buy_eff = impact_efficiency(up_impact, buy_sum)
        book_bid, book_cover = coverage_sum(series["book"][t - PRIMARY_W : t, 1])
        book_ask, _ = coverage_sum(series["book"][t - PRIMARY_W : t, 0])
        win_bid, _ = coverage_sum(series["window"][t - PRIMARY_W : t, 1])
        win_ask, _ = coverage_sum(series["window"][t - PRIMARY_W : t, 0])
        obs_pos_bid, _ = coverage_sum(series["observed_pos"][t - PRIMARY_W : t, 1])
        obs_neg_bid, _ = coverage_sum(series["observed_neg"][t - PRIMARY_W : t, 1])
        fixed_ask, fixed_bid = _fixed_book(series["snaps"], t, PRIMARY_W)
        half = PRIMARY_W // 2
        sell_a, _ = coverage_sum(sell[t - PRIMARY_W : t - half])
        sell_b, _ = coverage_sum(sell[t - half : t])
        buy_a, _ = coverage_sum(buy[t - PRIMARY_W : t - half])
        buy_b, _ = coverage_sum(buy[t - half : t])
        if trade_bad:
            sell_a = sell_b = buy_a = buy_b = None
        ret_a = pct_change(_finite(mid[t - half]), _finite(mid[t - PRIMARY_W]))
        ret_b = pct_change(_finite(mid[t]), _finite(mid[t - half]))
        up_a, down_a = directional_impact(ret_a)
        up_b, down_b = directional_impact(ret_b)
        bid_path = resistance[t - PRIMARY_W : t + 1, dist_100, 1]
        ask_path = resistance[t - PRIMARY_W : t + 1, dist_100, 0]
        vol = _vol(mid[t - PRIMARY_W : t + 1])
        primary = _future(mid, t + PRIMARY_D, PRIMARY_H, 0.005)
        row = {
            "day": day,
            "t": t,
            "utc": datetime.fromtimestamp(day0.timestamp() + t, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "on_5min": t % 300 == 0,
            "on_900": t >= 900 and (t - 900) % 900 == 0,
            "prior_return": price_return,
            "prior_dir": price_direction(_finite(mid[t]), _finite(mid[t - PRIMARY_W])),
            "vol": vol,
            "spread": _finite(series["spread"][t]),
            "buy": buy_sum,
            "sell": sell_sum,
            "total": total,
            "delta": delta,
            "imbalance": imbalance,
            "trade_gap": trade_bad,
            "bid_start": bid_start,
            "ask_start": ask_start,
            "bid_end": bid_end,
            "ask_end": ask_end,
            "bid_coverage": finite_stats(bid_path)["coverage"],
            "rel_sell": rel_sell,
            "rel_buy": rel_buy,
            "down_impact": down_impact,
            "up_impact": up_impact,
            "sell_eff": sell_eff,
            "buy_eff": buy_eff,
            "norm_sell": normalized_impact(down_impact, rel_sell),
            "norm_buy": normalized_impact(up_impact, rel_buy),
            "book_bid": book_bid,
            "book_ask": book_ask,
            "book_coverage": book_cover,
            "window_bid": win_bid,
            "window_ask": win_ask,
            "observed_pos_bid": obs_pos_bid,
            "observed_neg_bid": obs_neg_bid,
            "fixed_book_bid": fixed_bid,
            "fixed_book_ask": fixed_ask,
            "repl_bid": int(series["repl_bid"][t - PRIMARY_W : t].sum()),
            "repl_ask": int(series["repl_ask"][t - PRIMARY_W : t].sum()),
            "sell_half_fades": None if sell_a is None or sell_b is None else sell_b < sell_a,
            "buy_half_fades": None if buy_a is None or buy_b is None else buy_b < buy_a,
            "down_impact_half_fades": None if down_a is None or down_b is None else down_b < down_a,
            "up_impact_half_fades": None if up_a is None or up_b is None else up_b < up_a,
            "sell_eff_half_fades": _fade(impact_efficiency(down_a, sell_a), impact_efficiency(down_b, sell_b)),
            "buy_eff_half_fades": _fade(impact_efficiency(up_a, buy_a), impact_efficiency(up_b, buy_b)),
            "bid_resistance_up": None if bid_start is None or bid_end is None else bid_end > bid_start,
            "ask_resistance_up": None if ask_start is None or ask_end is None else ask_end > ask_start,
            "bid_resistance_down": None if bid_start is None or bid_end is None else bid_end < bid_start,
            "ask_resistance_down": None if ask_start is None or ask_end is None else ask_end < ask_start,
            "bid_replenishment": series["repl_bid"][t - PRIMARY_W : t].sum() >= 1,
            "ask_replenishment": series["repl_ask"][t - PRIMARY_W : t].sum() >= 1,
            "bid_book_negative": None if book_bid is None else book_bid < 0,
            "ask_book_negative": None if book_ask is None else book_ask < 0,
            "fp": primary["outcome"],
            "future_return": primary["return_pct"],
            "future_up": primary["up"],
            "future_down": primary["down"],
            "future_vol": primary["vol"],
            "future_range": primary["range"],
            "touch": primary["touch"],
            "reference": primary.get("reference"),
            "upper": primary.get("upper"),
            "lower": primary.get("lower"),
        }
        row.update(_opi(price_return, buy_sum, sell_sum))
        for delay in DELAYS:
            found = _future(mid, t + delay, PRIMARY_H, 0.005)
            row[f"fp_d{delay}"] = found["outcome"]
            row[f"ret_d{delay}"] = found["return_pct"]
        for horizon in HORIZONS:
            found = _future(mid, t + PRIMARY_D, horizon, 0.005)
            row[f"fp_h{horizon}"] = found["outcome"]
            row[f"ret_h{horizon}"] = found["return_pct"]
        for distance, name in ((0.0025, "025"), (0.01, "100")):
            found = _future(mid, t + PRIMARY_D, PRIMARY_H, distance)
            row[f"fp_{name}"] = found["outcome"]
        labels = {
            "rel_sell": rel_sell,
            "rel_buy": rel_buy,
            "down_impact": down_impact,
            "up_impact": up_impact,
            "sell_eff": sell_eff,
            "buy_eff": buy_eff,
        }
        for name, value in labels.items():
            row[f"bucket_{name}"] = bucket(past[name], value)
            if value is not None and np.isfinite(value):
                past[name].append(float(value))
        row.update(hypothesis_flags(row))
        rows.append(row)
    return rows


def _finite(value: float) -> float | None:
    if value is None or not np.isfinite(value):
        return None
    return float(value)


def _fade(first: float | None, second: float | None) -> bool | None:
    if first is None or second is None:
        return None
    return second < first


def _vol(path: np.ndarray) -> float | None:
    if not np.isfinite(path).all() or np.any(path <= 0):
        return None
    logs = np.diff(np.log(path))
    if logs.size < 2:
        return None
    return float(np.std(logs, ddof=1))


def result_rows(rows: list[dict], grid_name: str, key: str) -> list[dict]:
    chosen = [row for row in rows if _grid(row, grid_name)]
    out = []
    for variant in CONTEXT:
        state = [row for row in chosen if row[variant] is True]
        base = [row for row in chosen if row["prior_dir"] == CONTEXT[variant] and row[key] in ("UPPER_FIRST", "LOWER_FIRST", "NEITHER_REACHED")]
        outcomes = [row[key] for row in state]
        counts = passage_counts(outcomes)
        base_counts = passage_counts([row[key] for row in base])
        returns = [row["future_return"] for row in state if row["future_return"] is not None and key == "fp"]
        if key != "fp":
            returns = []
        expected = EXPECT[variant]
        state_p = counts["upper_first_probability"] if expected == "upper" else counts["lower_first_probability"]
        base_p = base_counts["upper_first_probability"] if expected == "upper" else base_counts["lower_first_probability"]
        out.append({
            "grid": grid_name,
            "variant": variant,
            "context": CONTEXT[variant],
            "expected": expected,
            **counts,
            "median_future_return": _median(returns),
            "mean_future_return": None if not returns else float(np.mean(returns)),
            "median_max_upward_excursion": _median([row["future_up"] for row in state if row["future_up"] is not None]),
            "median_max_downward_excursion": _median([row["future_down"] for row in state if row["future_down"] is not None]),
            "baseline_upper_first_probability": base_counts["upper_first_probability"],
            "baseline_lower_first_probability": base_counts["lower_first_probability"],
            "baseline_valid_sample_count": base_counts["valid_sample_count"],
            "state_probability": state_p,
            "baseline_probability": base_p,
            "absolute_probability_difference": None if state_p is None or base_p is None else state_p - base_p,
            "same_sample_family": "baseline is every valid same-direction decision on this grid, including the state cases",
        })
    return out


def _grid(row: dict, name: str) -> bool:
    if name == "minute":
        return True
    if name == "five_minute":
        return bool(row["on_5min"])
    return bool(row["on_900"])


def _median(values: list[float]) -> float | None:
    clean = [value for value in values if value is not None and np.isfinite(value)]
    if not clean:
        return None
    return float(np.median(clean))


def hypothesis_status(per_day: dict[str, list[dict]]) -> dict:
    """Apply the frozen rule. Minute-grid lifts are not an input."""
    out = {}
    for variant in CONTEXT:
        lifts = []
        counts = []
        for day, rows in per_day.items():
            found = next(row for row in rows if row["variant"] == variant and row["grid"] == "non_overlapping_900")
            lifts.append(None if found["absolute_probability_difference"] is None else found["absolute_probability_difference"] * 100.0)
            counts.append(found["valid_sample_count"])
        if any(count < 20 for count in counts):
            status = "INSUFFICIENT_DATA"
        elif all(lift is not None and lift >= 10 for lift in lifts):
            status = "PRELIMINARY_EXPLORATORY_SUPPORT"
        elif any(lift is not None and lift >= 10 for lift in lifts):
            status = "MIXED_RESULTS"
        else:
            status = "NO_OBSERVED_SUPPORT"
        out[variant] = {"status": status, "lifts_percentage_points": lifts, "counts": counts}
    return out


def matched_controls(rows: list[dict], seed: int = 20261128) -> list[dict]:
    rng = np.random.default_rng(seed)
    pool = [row for row in rows if row["on_900"]]
    report = []
    for variant, context in CONTEXT.items():
        cases = [row for row in pool if row[variant] is True]
        unmatched = 0
        control_outcomes = []
        for case in cases:
            options = []
            for other in pool:
                if other["t"] == case["t"] or other["prior_dir"] != context:
                    continue
                if other[variant] is True:
                    continue
                if abs(other["t"] - case["t"]) < 900:
                    continue
                if case["prior_return"] is None or other["prior_return"] is None:
                    continue
                if abs(other["prior_return"] - case["prior_return"]) > 0.10:
                    continue
                if not _ratio_ok(case.get("vol"), other.get("vol")):
                    continue
                if not _ratio_ok(case.get("total"), other.get("total")):
                    continue
                if case.get("spread") is None or other.get("spread") is None:
                    continue
                if abs(case["spread"] - other["spread"]) > 0.00001:
                    continue
                if abs(case["t"] // 3600 - other["t"] // 3600) > 2:
                    continue
                options.append(other)
            if not options:
                unmatched += 1
                continue
            pick = options[int(rng.integers(0, len(options)))]
            control_outcomes.append(pick["fp"])
        case_counts = passage_counts([row["fp"] for row in cases])
        control_counts = passage_counts(control_outcomes)
        report.append({
            "variant": variant,
            "cases": len(cases),
            "matched": len(control_outcomes),
            "unmatched": unmatched,
            "case_upper": case_counts["upper_first_probability"],
            "case_lower": case_counts["lower_first_probability"],
            "control_upper": control_counts["upper_first_probability"],
            "control_lower": control_counts["lower_first_probability"],
            "control_valid": control_counts["valid_sample_count"],
        })
    return report


def _ratio_ok(left: float | None, right: float | None) -> bool:
    if left is None or right is None or not np.isfinite(left) or not np.isfinite(right) or left <= 0 or right <= 0:
        return False
    ratio = right / left
    return 0.5 <= ratio <= 2.0
