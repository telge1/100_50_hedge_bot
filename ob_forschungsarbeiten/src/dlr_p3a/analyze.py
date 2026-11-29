"""Causal window features and outcome groups.

Features read the state known at T and the half-open interval [T-W, T).
Index t is the book at time T. Trades in that interval are buy[t-W:t].
Book changes in that interval are book[t-W+1:t+1], because book[t] is the
change during the second that ends at T. Future labels start at T+delay.
"""

from __future__ import annotations

from decimal import Decimal

import numpy as np

from src.dlr_p2.conventions import DISTANCES
from src.dlr_p3.measure import coverage_sum, pct_change
from src.dlr_p3a.pass_day import N

WINDOWS = (30, 60, 180, 300, 900)
BINS = ((900, 600), (600, 300), (300, 180), (180, 60), (60, 0))
DIST_KEYS = tuple(key for key, _dist in DISTANCES)
PASSAGES = (("010", 0.001), ("020", 0.002), ("025", 0.0025), ("050", 0.005), ("075", 0.0075), ("100", 0.01))
ZONES = (
    ("000_010", None, 0),
    ("010_025", 0, 1),
    ("025_050", 1, 2),
    ("050_075", 2, 3),
    ("075_100", 3, 4),
    ("100_150", 4, 5),
    ("150_200", 5, 6),
)
PRIMARY_DELAY = 5
PRIMARY_H = 900
FLAT_TICKS = 2
TICK = 0.00001
MIN_NOTIONAL = 1000.0


def decisions() -> np.ndarray:
    return np.arange(900, N - 30 - 1800, 60, dtype=int)


def on_grid(t: int, step: int, offset: int) -> bool:
    return (int(t) - offset) % step == 0 and int(t) >= offset


def classify_touch(up_at, down_at, seen_end: bool) -> tuple[str, str | None]:
    if up_at is None and down_at is None:
        return ("RANGE_NO_TARGET" if seen_end else "DATA_INCOMPLETE"), None
    if up_at is not None and down_at is not None and up_at == down_at:
        return "AMBIGUOUS", None
    if down_at is None or (up_at is not None and up_at < down_at):
        return "UP_FIRST", ("UP_THEN_DOWN" if down_at is not None else None)
    return "DOWN_FIRST", ("DOWN_THEN_UP" if up_at is not None else None)


def scan_distances(times: np.ndarray, prices: np.ndarray, reference: float, distances: tuple[float, ...], end_time: int) -> list[dict]:
    blank = {"outcome": "DATA_INCOMPLETE", "reversal": None}
    if reference is None or not np.isfinite(reference) or reference <= 0:
        return [dict(blank) for _ in distances]
    upper = [reference * (1.0 + dist) for dist in distances]
    lower = [reference * (1.0 - dist) for dist in distances]
    up_at = [None] * len(distances)
    down_at = [None] * len(distances)
    seen_end = False
    broken = False
    for stamp, price in zip(times, prices):
        stamp = int(stamp)
        if stamp > end_time:
            break
        if not np.isfinite(price):
            broken = True
            break
        seen_end = seen_end or stamp == end_time
        for i, dist in enumerate(distances):
            if up_at[i] is None and price >= upper[i]:
                up_at[i] = stamp
            if down_at[i] is None and price <= lower[i]:
                down_at[i] = stamp
    if times.size and int(times[-1]) >= end_time:
        seen_end = True
    out = []
    for i in range(len(distances)):
        if broken and up_at[i] is None and down_at[i] is None:
            out.append(dict(blank))
            continue
        outcome, reversal = classify_touch(up_at[i], down_at[i], seen_end and not broken)
        if broken:
            reversal = reversal if up_at[i] is not None and down_at[i] is not None else None
            if outcome == "RANGE_NO_TARGET":
                outcome = "DATA_INCOMPLETE"
        out.append({"outcome": outcome, "reversal": reversal})
    return out


def cohens_d(left: np.ndarray, right: np.ndarray) -> float | None:
    left = np.asarray(left, dtype=float)
    right = np.asarray(right, dtype=float)
    left = left[np.isfinite(left)]
    right = right[np.isfinite(right)]
    if left.size < 2 or right.size < 2:
        return None
    pooled = np.sqrt(((left.size - 1) * left.var(ddof=1) + (right.size - 1) * right.var(ddof=1)) / (left.size + right.size - 2))
    if pooled == 0:
        return 0.0
    return float((left.mean() - right.mean()) / pooled)


def _ratio(notional: float | None, depth: float | None) -> float | None:
    if notional is None or depth is None or not np.isfinite(notional) or not np.isfinite(depth) or depth <= 0:
        return None
    return float(notional / depth)


def _impact(signed: float | None, notional: float | None) -> float | None:
    if signed is None or notional is None or not np.isfinite(signed) or not np.isfinite(notional) or notional < MIN_NOTIONAL:
        return None
    return float(signed / (notional / 1_000_000.0))


def _direction(later: float | None, earlier: float | None) -> str | None:
    if later is None or earlier is None or not np.isfinite(later) or not np.isfinite(earlier):
        return None
    if abs(later - earlier) <= FLAT_TICKS * TICK:
        return "flat"
    return "up" if later > earlier else "down"


def _at(values: np.ndarray, index: int) -> float | None:
    if index < 0 or index >= values.shape[0] or not np.isfinite(values[index]):
        return None
    return float(values[index])


def _gap(gaps: list[tuple[int, int]], left_ms: int, right_ms: int) -> bool:
    return any(g1 > left_ms and g0 < right_ms for g0, g1 in gaps)


def _stats(values: np.ndarray) -> dict:
    finite = values[np.isfinite(values)]
    cover = float(np.isfinite(values).mean()) if values.size else 0.0
    if finite.size == 0:
        return {"mean": None, "median": None, "min": None, "max": None, "std": None, "coverage": cover, "start": None, "end": None}
    return {
        "mean": float(finite.mean()),
        "median": float(np.median(finite)),
        "min": float(finite.min()),
        "max": float(finite.max()),
        "std": float(finite.std(ddof=1)) if finite.size > 1 else 0.0,
        "coverage": cover,
        "start": float(values[0]) if np.isfinite(values[0]) else None,
        "end": float(values[-1]) if np.isfinite(values[-1]) else None,
    }


def cvd_line(buy: np.ndarray, sell: np.ndarray, gaps: list[tuple[int, int]], day_s: int) -> tuple[np.ndarray, np.ndarray]:
    """Canonical CVD on one-second measured bars. A gap breaks the segment."""
    from research_charts.orderflow_indicators import apply_cvd

    bars = []
    for sec in range(N):
        left = sec * 1000
        broken = _gap(gaps, left, left + 1000)
        bars.append({
            "time": day_s + sec,
            "status": "GAP" if broken else "MEASURED",
            "delta_usdt": None if broken else f"{buy[sec] - sell[sec]:.2f}",
        })
    apply_cvd(bars, reset="utc_day")
    cvd = np.full(N, np.nan)
    segment = np.full(N, -1, dtype=np.int32)
    for sec, bar in enumerate(bars):
        if bar.get("cvd_usdt") is not None:
            cvd[sec] = float(bar["cvd_usdt"])
            segment[sec] = int(bar["segment_id"])
    return cvd, segment


def cvd_change(cvd: np.ndarray, segment: np.ndarray, t: int, width: int) -> float | None:
    end = t - 1
    start = t - width - 1
    if start < 0 or not np.isfinite(cvd[end]) or not np.isfinite(cvd[start]):
        return None
    if int(segment[end]) < 0 or int(segment[end]) != int(segment[start]):
        return None
    return float(cvd[end] - cvd[start])


def _opi(signed: float | None, buy: float | None, sell: float | None, fn) -> float | None:
    if signed is None or buy is None or sell is None:
        return None
    raw = fn(
        price_change_pct=Decimal(str(signed)),
        buy_usdt=Decimal(str(buy)),
        sell_usdt=Decimal(str(sell)),
        delta_usdt=Decimal(str(buy - sell)),
        total_usdt=Decimal(str(buy + sell)),
    )
    return None if raw["opi_delta"] is None else float(raw["opi_delta"])


def _residual(past_ret: list[float], past_notional: list[float], current: float | None, notional: float | None) -> float | None:
    if current is None or notional is None or len(past_ret) < 20:
        return None
    edges = np.quantile(np.asarray(past_notional, dtype=float), [0.2, 0.4, 0.6, 0.8])
    bin_id = int(np.digitize([notional], edges)[0])
    members = [value for value, size in zip(past_ret, past_notional) if int(np.digitize([size], edges)[0]) == bin_id]
    if len(members) < 20:
        return None
    return float(current - float(np.median(members)))


def _carry(times: np.ndarray, prices: np.ndarray, end_time: int, hold: float | None) -> tuple[np.ndarray, np.ndarray]:
    if hold is None or not np.isfinite(hold):
        return times, prices
    if times.size and int(times[-1]) >= end_time:
        return times, prices
    return np.append(times, end_time), np.append(prices, hold)


def _future_methods(series: dict, trades: dict, t: int) -> dict:
    start = t + PRIMARY_DELAY
    end = start + PRIMARY_H
    ref = _at(series["mid"], start)
    hold = _at(series["mid"], end)
    times = np.arange(start, end + 1)
    path = series["mid"][start : end + 1]
    distances = tuple(dist for _name, dist in PASSAGES)
    second = scan_distances(times, path, ref or np.nan, distances, end)
    ev_ms = series["event_ms"]
    left = int(np.searchsorted(ev_ms, start * 1000, side="right"))
    right = int(np.searchsorted(ev_ms, end * 1000, side="right"))
    ev_t, ev_p = _carry(ev_ms[left:right], series["event_mid"][left:right], end * 1000, hold)
    event = scan_distances(ev_t, ev_p, ref or np.nan, distances, end * 1000)
    trade_gap = _gap(trades["gaps"], start * 1000, end * 1000)
    if trade_gap or trades["trade_ms"].size == 0:
        trade = [{"outcome": "DATA_INCOMPLETE", "reversal": None} for _ in PASSAGES]
    else:
        ms = trades["trade_ms"]
        px = trades["trade_px"]
        ref_i = int(np.searchsorted(ms, start * 1000, side="right")) - 1
        trade_ref = None if ref_i < 0 or start * 1000 - int(ms[ref_i]) > 60_000 else float(px[ref_i])
        left_t = ref_i + 1
        right_t = int(np.searchsorted(ms, end * 1000, side="right"))
        tr_t, tr_p = _carry(ms[left_t:right_t], px[left_t:right_t], end * 1000, trade_ref if hold is not None else None)
        trade = scan_distances(tr_t, tr_p, trade_ref or np.nan, distances, end * 1000)
    out = {}
    for i, (name, _dist) in enumerate(PASSAGES):
        out[f"g1s_{name}"] = second[i]["outcome"]
        out[f"gevent_{name}"] = event[i]["outcome"]
        out[f"gtrade_{name}"] = trade[i]["outcome"]
        if name == "025":
            out["reversal_025"] = second[i]["reversal"]
    return out


def _path_labels(mid: np.ndarray, t: int) -> dict:
    start = t + PRIMARY_DELAY
    ref = _at(mid, start)
    out = {}
    if ref is None:
        for key in ("ret_60", "ret_180", "ret_300", "ret_600", "ret_900", "ret_1800", "max_up_900", "max_down_900", "range_900", "vol_900", "t_max_up", "t_max_down"):
            out[key] = None
        return out
    for horizon, key in ((60, "ret_60"), (180, "ret_180"), (300, "ret_300"), (600, "ret_600"), (900, "ret_900"), (1800, "ret_1800")):
        out[key] = pct_change(_at(mid, start + horizon), ref)
    path = mid[start : start + PRIMARY_H + 1]
    if not np.isfinite(path).all() or np.any(path <= 0):
        out.update({"max_up_900": None, "max_down_900": None, "range_900": None, "vol_900": None, "t_max_up": None, "t_max_down": None})
        return out
    logs = np.diff(np.log(path))
    out["max_up_900"] = (float(path.max()) / ref - 1.0) * 100.0
    out["max_down_900"] = (float(path.min()) / ref - 1.0) * 100.0
    out["range_900"] = (float(path.max()) / float(path.min()) - 1.0) * 100.0
    out["vol_900"] = float(np.std(logs, ddof=1)) if logs.size > 1 else None
    out["t_max_up"] = int(np.argmax(path))
    out["t_max_down"] = int(np.argmin(path))
    return out


def _zone_series(resistance: np.ndarray, t: int, width: int, side: int) -> np.ndarray:
    block = resistance[t - width : t + 1, :, side]
    zones = np.empty((block.shape[0], len(ZONES)))
    for i, (_name, near, far) in enumerate(ZONES):
        far_v = block[:, far]
        near_v = np.zeros(block.shape[0]) if near is None else block[:, near]
        zones[:, i] = np.where(np.isfinite(far_v) & np.isfinite(near_v), far_v - near_v, np.nan)
    return zones


def frame(series: dict, trades: dict, day_s: int) -> tuple[dict, dict]:
    from research_charts.orderflow_price_impact_v1 import compute_opi_metrics

    ts = decisions()
    cvd, segment = cvd_line(trades["buy"], trades["sell"], trades["gaps"], day_s)
    dist_100 = DIST_KEYS.index("100")
    features: dict[str, list] = {"t": []}
    labels: dict[str, list] = {"t": []}
    base = (
        "signed", "abs_ret", "vol", "range", "max_up", "max_down", "spread",
        "buy", "sell", "total", "delta", "imbalance", "buy_n", "sell_n",
        "signed_impact", "cvd", "opi",
        "repl_bid_n", "repl_bid_notional", "repl_ask_n", "repl_ask_notional",
        "book_bid", "book_ask", "book_bid_early", "book_bid_late", "book_ask_early", "book_ask_late",
    )
    for width in WINDOWS:
        for name in base:
            features[f"w{width}_{name}"] = []
        for dist in DIST_KEYS:
            for name in ("bid_start", "ask_start", "bid_end", "ask_end", "bid_mean", "ask_mean", "bid_median", "ask_median", "bid_std", "ask_std", "coverage", "rel_sell_start", "rel_buy_start", "rel_sell_end", "rel_buy_end", "rel_sell_mean", "rel_buy_mean", "rel_sell_median", "rel_buy_median"):
                features[f"w{width}_d{dist}_{name}"] = []
        for zone, _near, _far in ZONES:
            for name in ("bid_end", "ask_end", "bid_mean", "ask_mean", "bid_median", "ask_median", "coverage"):
                features[f"w{width}_z{zone}_{name}"] = []
    for left, right in BINS:
        for name in ("buy", "sell", "delta", "signed", "book_bid", "book_ask", "repl_notional", "bid", "ask", "rel_sell"):
            features[f"bin_{left}_{right}_{name}"] = []
    features["prior_dir"] = []
    features["residual_w300"] = []
    label_keys = [
        "ret_60", "ret_180", "ret_300", "ret_600", "ret_900", "ret_1800",
        "max_up_900", "max_down_900", "range_900", "vol_900", "t_max_up", "t_max_down", "reversal_025",
    ]
    for name, _dist in PASSAGES:
        label_keys.extend((f"g1s_{name}", f"gevent_{name}", f"gtrade_{name}"))
    for key in label_keys:
        labels[key] = []
    past_ret: list[float] = []
    past_notional: list[float] = []
    for n_done, t in enumerate(ts):
        if n_done % 200 == 0:
            print(f"frame {n_done}/{len(ts)}", flush=True)
        t = int(t)
        features["t"].append(t)
        labels["t"].append(t)
        features["prior_dir"].append(_direction(_at(series["mid"], t), _at(series["mid"], t - 300)))
        pair_300 = _trade_block(trades, t, 300)
        signed_300 = pct_change(_at(series["mid"], t), _at(series["mid"], t - 300))
        residual = _residual(past_ret, past_notional, signed_300, None if pair_300 is None else pair_300["total"])
        features["residual_w300"].append(residual)
        if signed_300 is not None and pair_300 is not None:
            past_ret.append(signed_300)
            past_notional.append(pair_300["total"])
        for width in WINDOWS:
            signed = pct_change(_at(series["mid"], t), _at(series["mid"], t - width))
            path = series["mid"][t - width : t + 1]
            path_ok = path.size == width + 1 and np.isfinite(path).all() and np.all(path > 0)
            logs = np.diff(np.log(path)) if path_ok else np.asarray([])
            pair = _trade_block(trades, t, width)
            buy = None if pair is None else pair["buy"]
            sell = None if pair is None else pair["sell"]
            total = None if pair is None else pair["total"]
            delta = None if pair is None else pair["delta"]
            features[f"w{width}_signed"].append(signed)
            features[f"w{width}_abs_ret"].append(None if signed is None else abs(signed))
            features[f"w{width}_vol"].append(float(np.std(logs, ddof=1)) if logs.size > 1 else None)
            features[f"w{width}_range"].append((float(path.max()) / float(path.min()) - 1.0) * 100.0 if path_ok else None)
            features[f"w{width}_max_up"].append((float(path.max()) / float(path[0]) - 1.0) * 100.0 if path_ok else None)
            features[f"w{width}_max_down"].append((float(path.min()) / float(path[0]) - 1.0) * 100.0 if path_ok else None)
            spread = series["spread"][t - width : t]
            features[f"w{width}_spread"].append(float(np.nanmedian(spread)) if np.isfinite(spread).any() else None)
            features[f"w{width}_buy"].append(buy)
            features[f"w{width}_sell"].append(sell)
            features[f"w{width}_total"].append(total)
            features[f"w{width}_delta"].append(delta)
            features[f"w{width}_imbalance"].append(None if total in (None, 0) else delta / total)
            features[f"w{width}_buy_n"].append(None if pair is None else pair["buy_n"])
            features[f"w{width}_sell_n"].append(None if pair is None else pair["sell_n"])
            features[f"w{width}_signed_impact"].append(_impact(signed, total))
            features[f"w{width}_cvd"].append(None if pair is None else cvd_change(cvd, segment, t, width))
            features[f"w{width}_opi"].append(_opi(signed, buy, sell, compute_opi_metrics))
            features[f"w{width}_repl_bid_n"].append(int(series["repl_count"][t - width + 1 : t + 1, 1].sum()))
            features[f"w{width}_repl_bid_notional"].append(float(series["repl_notional"][t - width + 1 : t + 1, 1].sum()))
            features[f"w{width}_repl_ask_n"].append(int(series["repl_count"][t - width + 1 : t + 1, 0].sum()))
            features[f"w{width}_repl_ask_notional"].append(float(series["repl_notional"][t - width + 1 : t + 1, 0].sum()))
            book_bid, _cover = coverage_sum(series["book"][t - width + 1 : t + 1, dist_100, 1])
            book_ask, _cover = coverage_sum(series["book"][t - width + 1 : t + 1, dist_100, 0])
            half = width // 2
            early_b, _c = coverage_sum(series["book"][t - width + 1 : t - half + 1, dist_100, 1])
            late_b, _c = coverage_sum(series["book"][t - half + 1 : t + 1, dist_100, 1])
            early_a, _c = coverage_sum(series["book"][t - width + 1 : t - half + 1, dist_100, 0])
            late_a, _c = coverage_sum(series["book"][t - half + 1 : t + 1, dist_100, 0])
            features[f"w{width}_book_bid"].append(book_bid)
            features[f"w{width}_book_ask"].append(book_ask)
            features[f"w{width}_book_bid_early"].append(early_b)
            features[f"w{width}_book_bid_late"].append(late_b)
            features[f"w{width}_book_ask_early"].append(early_a)
            features[f"w{width}_book_ask_late"].append(late_a)
            for dist_i, dist in enumerate(DIST_KEYS):
                bid = series["resistance"][t - width : t, dist_i, 1]
                ask = series["resistance"][t - width : t, dist_i, 0]
                bid_s = _stats(bid)
                ask_s = _stats(ask)
                bid_end = _at(series["resistance"][:, dist_i, 1], t)
                ask_end = _at(series["resistance"][:, dist_i, 0], t)
                prefix = f"w{width}_d{dist}"
                features[f"{prefix}_bid_start"].append(bid_s["start"])
                features[f"{prefix}_ask_start"].append(ask_s["start"])
                features[f"{prefix}_bid_end"].append(bid_end)
                features[f"{prefix}_ask_end"].append(ask_end)
                features[f"{prefix}_bid_mean"].append(bid_s["mean"])
                features[f"{prefix}_ask_mean"].append(ask_s["mean"])
                features[f"{prefix}_bid_median"].append(bid_s["median"])
                features[f"{prefix}_ask_median"].append(ask_s["median"])
                features[f"{prefix}_bid_std"].append(bid_s["std"])
                features[f"{prefix}_ask_std"].append(ask_s["std"])
                features[f"{prefix}_coverage"].append(bid_s["coverage"])
                features[f"{prefix}_rel_sell_start"].append(_ratio(sell, bid_s["start"]))
                features[f"{prefix}_rel_buy_start"].append(_ratio(buy, ask_s["start"]))
                features[f"{prefix}_rel_sell_end"].append(_ratio(sell, bid_end))
                features[f"{prefix}_rel_buy_end"].append(_ratio(buy, ask_end))
                features[f"{prefix}_rel_sell_mean"].append(_ratio(sell, bid_s["mean"]))
                features[f"{prefix}_rel_buy_mean"].append(_ratio(buy, ask_s["mean"]))
                features[f"{prefix}_rel_sell_median"].append(_ratio(sell, bid_s["median"]))
                features[f"{prefix}_rel_buy_median"].append(_ratio(buy, ask_s["median"]))
            zones = _zone_series(series["resistance"], t, width, 1)
            zones_ask = _zone_series(series["resistance"], t, width, 0)
            for i, (zone, _near, _far) in enumerate(ZONES):
                obs = _stats(zones[:-1, i])
                obs_a = _stats(zones_ask[:-1, i])
                prefix = f"w{width}_z{zone}"
                features[f"{prefix}_bid_end"].append(float(zones[-1, i]) if np.isfinite(zones[-1, i]) else None)
                features[f"{prefix}_ask_end"].append(float(zones_ask[-1, i]) if np.isfinite(zones_ask[-1, i]) else None)
                features[f"{prefix}_bid_mean"].append(obs["mean"])
                features[f"{prefix}_ask_mean"].append(obs_a["mean"])
                features[f"{prefix}_bid_median"].append(obs["median"])
                features[f"{prefix}_ask_median"].append(obs_a["median"])
                features[f"{prefix}_coverage"].append(obs["coverage"])
        for left, right in BINS:
            pair = _trade_block(trades, t - right, left - right)
            features[f"bin_{left}_{right}_buy"].append(None if pair is None else pair["buy"])
            features[f"bin_{left}_{right}_sell"].append(None if pair is None else pair["sell"])
            features[f"bin_{left}_{right}_delta"].append(None if pair is None else pair["delta"])
            features[f"bin_{left}_{right}_signed"].append(pct_change(_at(series["mid"], t - right), _at(series["mid"], t - left)))
            book_b, _c = coverage_sum(series["book"][t - left + 1 : t - right + 1, dist_100, 1])
            book_a, _c = coverage_sum(series["book"][t - left + 1 : t - right + 1, dist_100, 0])
            features[f"bin_{left}_{right}_book_bid"].append(book_b)
            features[f"bin_{left}_{right}_book_ask"].append(book_a)
            features[f"bin_{left}_{right}_repl_notional"].append(float(series["repl_notional"][t - left + 1 : t - right + 1].sum()))
            bid_end = _at(series["resistance"][:, dist_100, 1], t - right)
            features[f"bin_{left}_{right}_bid"].append(bid_end)
            features[f"bin_{left}_{right}_ask"].append(_at(series["resistance"][:, dist_100, 0], t - right))
            features[f"bin_{left}_{right}_rel_sell"].append(_ratio(None if pair is None else pair["sell"], bid_end))
        found = _future_methods(series, trades, t)
        path_l = _path_labels(series["mid"], t)
        for key in label_keys:
            labels[key].append(found.get(key, path_l.get(key)))
    return features, labels


def _trade_block(trades: dict, t: int, width: int) -> dict | None:
    if width <= 0 or _gap(trades["gaps"], (t - width) * 1000, t * 1000):
        return None
    buy = float(trades["buy"][t - width : t].sum())
    sell = float(trades["sell"][t - width : t].sum())
    return {
        "buy": buy,
        "sell": sell,
        "total": buy + sell,
        "delta": buy - sell,
        "buy_n": int(trades["buy_n"][t - width : t].sum()),
        "sell_n": int(trades["sell_n"][t - width : t].sum()),
    }


def coverage_rows(features: dict) -> list[dict]:
    rows = []
    n = len(features["t"])
    for width in WINDOWS:
        for dist in DIST_KEYS:
            for norm in ("start", "mean", "median", "end"):
                col = f"w{width}_d{dist}_rel_sell_{norm}"
                values = np.asarray(features[col], dtype=float)
                valid = int(np.isfinite(values).sum())
                rows.append({
                    "observation_window": width,
                    "price_distance": dist,
                    "feature_family": "DEPTH_NORMALIZED_PRESSURE",
                    "normalization_variant": norm.upper(),
                    "expected": "COMPUTED",
                    "computed": "COMPUTED",
                    "valid_samples": valid,
                    "invalid_samples": n - valid,
                })
        for zone, _near, _far in ZONES:
            col = f"w{width}_z{zone}_bid_end"
            values = np.asarray(features[col], dtype=float)
            valid = int(np.isfinite(values).sum())
            rows.append({
                "observation_window": width,
                "price_distance": zone,
                "feature_family": "STATIC_ZONE",
                "normalization_variant": "END_DEPTH",
                "expected": "COMPUTED",
                "computed": "COMPUTED",
                "valid_samples": valid,
                "invalid_samples": n - valid,
            })
    for family, col in (
        ("PRICE_VOLATILITY", "w300_signed"),
        ("TRADE_DELTA", "w300_delta"),
        ("CANONICAL_CVD", "w300_cvd"),
        ("CANONICAL_OPI", "w300_opi"),
        ("DYNAMIC_BOOK", "w300_book_bid"),
        ("REPLENISHMENT", "w300_repl_bid_notional"),
        ("IMPACT_RESIDUAL", "residual_w300"),
    ):
        values = np.asarray(features[col], dtype=float)
        valid = int(np.isfinite(values).sum())
        rows.append({
            "observation_window": 300,
            "price_distance": "NA",
            "feature_family": family,
            "normalization_variant": "NA",
            "expected": "COMPUTED",
            "computed": "COMPUTED",
            "valid_samples": valid,
            "invalid_samples": n - valid,
        })
    for family in ("PRICE_MA", "ABSOLUTE_ORDER_LIFETIME"):
        rows.append({
            "observation_window": "NA",
            "price_distance": "NA",
            "feature_family": family,
            "normalization_variant": "NA",
            "expected": "BLOCKED",
            "computed": "NOT_AVAILABLE" if family == "PRICE_MA" else "METHODOLOGICAL_LIMITATION",
            "valid_samples": 0,
            "invalid_samples": n,
        })
    return rows
