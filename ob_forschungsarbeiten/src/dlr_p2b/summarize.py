"""Facts computed after the streaming pass. No second book engine."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np

from src.dlr_p2.conventions import PRICE_SCALE_INT

N = 86_400
PRE = (300, 60, 30, 10, 5)
POST = (5, 10, 30, 60, 300, 900)
HORIZON_LABELS = ["-300", "-60", "-30", "-10", "-5", "+5", "+10", "+30", "+60", "+300", "+900"]
ZONE_LABELS = ("0.00-0.10", "0.10-0.25", "0.25-0.50", "0.50-0.75", "0.75-1.00", "1.00-1.50", "1.50-2.00")


def iso(day0_ms: int, idx: int) -> str:
    return datetime.fromtimestamp(day0_ms / 1000 + idx, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sum(values: np.ndarray, start: int, end: int) -> float:
    return float(np.nansum(values[start:end]))


def share(window: np.ndarray, book: np.ndarray) -> dict:
    mask = np.isfinite(window) & np.isfinite(book)
    w = window[mask]
    b = book[mask]
    abs_w = float(np.abs(w).sum())
    abs_b = float(np.abs(b).sum())
    return {
        "seconds": int(mask.sum()),
        "sum_window": float(w.sum()),
        "sum_book": float(b.sum()),
        "sum_abs_window": abs_w,
        "sum_abs_book": abs_b,
        "abs_window_share": None if abs_w + abs_b == 0 else abs_w / (abs_w + abs_b),
        "seconds_window_larger": int(np.sum(np.abs(w) > np.abs(b))),
    }


def zone_table(bundle) -> list[dict]:
    rows = []
    for side, side_i in (("ask", 0), ("bid", 1)):
        notion = bundle["zone_notional"][:, :, side_i]
        complete = np.all(np.isfinite(notion), axis=1)
        for zone, label in enumerate(ZONE_LABELS):
            level = notion[complete, zone]
            total = notion[complete].sum(axis=1)
            book = bundle["zone_book"][complete, zone, side_i]
            window = bundle["zone_window"][complete, zone, side_i]
            share_values = np.divide(level, total, out=np.full(level.shape, np.nan), where=total > 0)
            rows.append(
                {
                    "side": side,
                    "zone": label,
                    "seconds": int(complete.sum()),
                    "median_notional": float(np.median(level)),
                    "median_share_of_2pct": float(np.nanmedian(share_values)),
                    "sum_abs_book_change": float(np.nansum(np.abs(book))),
                    "sum_abs_window": float(np.nansum(np.abs(window))),
                    "sum_book_change": float(np.nansum(book)),
                }
            )
    return rows


def hist_percentile(hist_row: np.ndarray, pct: float) -> float:
    total = int(hist_row.sum())
    if total == 0:
        return 0.0
    target = total * pct
    acc = 0
    for i, count in enumerate(hist_row):
        acc += int(count)
        if acc >= target:
            return float((i + 1) * 1000)
    return float(hist_row.size * 1000)


def persistence_rows(bundle, day0_ms: int) -> tuple[list[dict], dict]:
    mid = bundle["mid"]
    p95 = {
        "bid": hist_percentile(bundle["hist"][1], 0.95),
        "ask": hist_percentile(bundle["hist"][0], 0.95),
    }
    p99 = {
        "bid": hist_percentile(bundle["hist"][1], 0.99),
        "ask": hist_percentile(bundle["hist"][0], 0.99),
    }
    ranked = {"bid": [], "ask": []}
    for (side, price), row in bundle["persist"].items():
        first, last, count, max_n, min_n, first_n, last_n, min_bps, n_at_near, sec_near = row
        price_f = price / PRICE_SCALE_INT
        dist = np.abs(mid - price_f)
        dist[~np.isfinite(mid)] = np.inf
        approach = int(np.argmin(dist))
        ranked[side].append(
            {
                "side": side,
                "absolute_price": price_f,
                "first_observed_timestamp": iso(day0_ms, first),
                "last_observed_timestamp": iso(day0_ms, last),
                "initial_notional": first_n,
                "maximum_notional": max_n,
                "minimum_notional": min_n,
                "current_notional": last_n,
                "observed_seconds": count,
                "span_seconds": last - first + 1,
                "closest_distance_bps_while_present": min_bps,
                "notional_at_closest_presence": n_at_near,
                "global_closest_timestamp": iso(day0_ms, approach),
                "global_closest_bps": float(dist[approach] * 10_000 / price_f) if price_f else None,
                "span_covers_closest_approach": bool(first <= approach <= last),
                "left_before_global_closest": bool(last < approach - 5),
                "coverage_status": "OBSERVED_WHILE_INSIDE_VISIBLE_BOOK",
            }
        )
    for side in ranked:
        ranked[side].sort(key=lambda item: -item["maximum_notional"])
    kept = []
    for side in ("bid", "ask"):
        for rank, item in enumerate(ranked[side][:100]):
            if rank < 10 or item["maximum_notional"] >= p95[side]:
                kept.append(item)
    clusters = []
    for side in ("bid", "ask"):
        big = [item for item in ranked[side] if item["maximum_notional"] >= p99[side]]
        big.sort(key=lambda item: item["absolute_price"])
        group: list[dict] = []
        for item in big:
            if group and item["absolute_price"] - group[-1]["absolute_price"] > 0.00003:
                clusters.append(_cluster(side, group))
                group = []
            group.append(item)
        if group:
            clusters.append(_cluster(side, group))
    return kept, {
        "level_second_p95_usdt": p95,
        "level_second_p99_usdt": p99,
        "top10": {side: ranked[side][:10] for side in ranked},
        "clusters_above_p99": clusters[:40],
    }


def _cluster(side: str, group: list[dict]) -> dict:
    return {
        "side": side,
        "price_low": group[0]["absolute_price"],
        "price_high": group[-1]["absolute_price"],
        "levels": len(group),
        "sum_of_max_notional": float(sum(item["maximum_notional"] for item in group)),
    }


def _top(values: np.ndarray, k: int, negative: bool) -> np.ndarray:
    idx = np.flatnonzero(np.isfinite(values))
    if idx.size == 0:
        return idx
    order = np.argsort(values[idx])
    chosen = order[:k] if negative else order[-k:][::-1]
    return idx[chosen]


def largest_events(bundle, day0_ms: int) -> tuple[list[dict], dict]:
    bid = bundle["book_bid"]
    ask = bundle["book_ask"]
    finite_b = bid[np.isfinite(bid)]
    finite_a = ask[np.isfinite(ask)]
    percentiles = {
        "bid_abs": {name: float(np.quantile(np.abs(finite_b), q)) for name, q in (("p95", 0.95), ("p99", 0.99), ("p99_5", 0.995))},
        "ask_abs": {name: float(np.quantile(np.abs(finite_a), q)) for name, q in (("p95", 0.95), ("p99", 0.99), ("p99_5", 0.995))},
        "bid_signed": {name: float(np.quantile(finite_b, q)) for name, q in (("p05", 0.05), ("p01", 0.01), ("p00_5", 0.005), ("p95", 0.95), ("p99", 0.99), ("p99_5", 0.995))},
        "ask_signed": {name: float(np.quantile(finite_a, q)) for name, q in (("p05", 0.05), ("p01", 0.01), ("p00_5", 0.005), ("p95", 0.95), ("p99", 0.99), ("p99_5", 0.995))},
    }
    p95_b = percentiles["bid_abs"]["p95"]
    p95_a = percentiles["ask_abs"]["p95"]
    rows = []
    specs = (
        ("bid_decrease", bid, True, "bid"),
        ("bid_increase", bid, False, "bid"),
        ("ask_decrease", ask, True, "ask"),
        ("ask_increase", ask, False, "ask"),
    )
    for category, series, negative, side in specs:
        for idx in _top(series, 20, negative):
            rows.append(_event_row(bundle, day0_ms, int(idx), category, side, float(series[idx])))
    both = np.flatnonzero(np.isfinite(bid) & np.isfinite(ask) & (np.abs(bid) >= p95_b) & (np.abs(ask) >= p95_a))
    if both.size:
        score = np.abs(bid[both]) + np.abs(ask[both])
        for idx in both[np.argsort(-score)[:20]]:
            rows.append(_event_row(bundle, day0_ms, int(idx), "both_sides", "both", float(bid[idx] + ask[idx])))
    for category in {row["category"] for row in rows}:
        _decluster([row for row in rows if row["category"] == category])
    return rows, percentiles


def _event_row(bundle, day0_ms: int, idx: int, category: str, side: str, book_change: float) -> dict:
    t0 = idx - 1
    window = float(bundle["win_bid"][idx] if side == "bid" else bundle["win_ask"][idx] if side == "ask" else np.nan)
    return {
        "category": category,
        "side": side,
        "from_idx": t0,
        "from_utc": iso(day0_ms, t0),
        "book_change": book_change,
        "window_shift": window,
        "mid_before": float(bundle["mid"][t0]) if t0 >= 0 else None,
        "decluster_kept": False,
    }


def _decluster(rows: list[dict]) -> None:
    rows.sort(key=lambda row: -abs(row["book_change"]))
    kept = []
    for row in rows:
        row["decluster_kept"] = all(abs(row["from_idx"] - previous) >= 60 for previous in kept)
        if row["decluster_kept"]:
            kept.append(row["from_idx"])


def _window_stat(bundle, t0: int, horizon: int, forward: bool) -> dict | None:
    if forward:
        a, b = t0, t0 + horizon
        trade_a, trade_b = t0, t0 + horizon
    else:
        a, b = t0 - horizon, t0
        trade_a, trade_b = t0 - horizon, t0
    if a < 0 or b >= N:
        return None
    seg = bundle["mid"][a : b + 1]
    if not np.all(np.isfinite(seg)) or np.any(seg <= 0):
        return None
    base = float(seg[0])
    end = float(seg[-1])
    rets = np.diff(np.log(seg))
    return {
        "return_pct": (end / base - 1) * 100,
        "direction": "up" if end > base else "down" if end < base else "flat",
        "max_up_pct": (float(np.max(seg)) / base - 1) * 100,
        "max_down_pct": (float(np.min(seg)) / base - 1) * 100,
        "realized_vol": float(np.std(rets, ddof=1)) if rets.size > 1 else None,
        "buy_notional": float(bundle["buy"][trade_a:trade_b].sum()),
        "sell_notional": float(bundle["sell"][trade_a:trade_b].sum()),
    }


def attach_paths(bundle, rows: list[dict]) -> list[dict]:
    out = []
    for row in rows:
        enriched = dict(row)
        for horizon in PRE:
            enriched[f"pre_{horizon}"] = _window_stat(bundle, row["from_idx"], horizon, False)
        for horizon in POST:
            enriched[f"post_{horizon}"] = _window_stat(bundle, row["from_idx"], horizon, True)
        out.append(enriched)
    return out


def response_summary(rows: list[dict]) -> dict:
    summary = {}
    for category in ("bid_decrease", "ask_decrease", "bid_increase", "ask_increase"):
        chosen = [row for row in rows if row["category"] == category and row["decluster_kept"]]
        med, p25, p75 = [], [], []
        keys = [f"pre_{h}" for h in PRE] + [f"post_{h}" for h in POST]
        for key in keys:
            vals = [row[key]["return_pct"] for row in chosen if row.get(key)]
            if not vals:
                med.append(None)
                p25.append(None)
                p75.append(None)
                continue
            arr = np.array(vals, dtype=float)
            med.append(float(np.median(arr)))
            p25.append(float(np.quantile(arr, 0.25)))
            p75.append(float(np.quantile(arr, 0.75)))
        summary[category] = {"n": len(chosen), "median": med, "p25": p25, "p75": p75, "labels": HORIZON_LABELS}
    return summary


def crash_facts(bundle, day0_ms: int) -> dict:
    a, c = 51_300, 54_900
    mid = bundle["mid"]
    trough = a + int(np.nanargmin(mid[a:c]))
    peak = a + int(np.nanargmax(mid[a : trough + 1]))
    segment = mid[peak : trough + 1]
    near = np.flatnonzero(segment >= mid[peak] * (1 - 0.001))
    start = peak + int(near[-1]) if near.size else peak
    drop = float(mid[peak] - mid[trough])
    target = float(mid[trough] + 0.5 * drop)
    after = np.flatnonzero(mid[trough:c] >= target)
    recover = trough + int(after[0]) if after.size else None
    buckets = []
    for sec in range(a, c, 30):
        m0 = mid[sec]
        m1 = mid[min(sec + 30, c - 1)]
        buckets.append(
            {
                "utc": iso(day0_ms, sec),
                "mid_change_pct": None if not np.isfinite(m0) or not np.isfinite(m1) or m0 == 0 else (m1 / m0 - 1) * 100,
                "sell": _sum(bundle["sell"], sec, sec + 30),
                "buy": _sum(bundle["buy"], sec, sec + 30),
                "bid_book": _sum(bundle["book_bid"], sec, sec + 30),
                "bid_window": _sum(bundle["win_bid"], sec, sec + 30),
                "ask_book": _sum(bundle["book_ask"], sec, sec + 30),
                "bid_depth_start": None if not np.isfinite(bundle["depth_bid"][sec]) else float(bundle["depth_bid"][sec]),
            }
        )
    finite_buckets = [row for row in buckets if row["mid_change_pct"] is not None and row["sell"] > 0]
    quiet_sell = sorted(finite_buckets, key=lambda row: row["sell"] / max(abs(row["mid_change_pct"]), 0.01), reverse=True)[:5]
    return {
        "peak_utc": iso(day0_ms, peak),
        "peak_mid": float(mid[peak]),
        "decline_start_utc": iso(day0_ms, start),
        "decline_start_mid": float(mid[start]),
        "trough_utc": iso(day0_ms, trough),
        "trough_mid": float(mid[trough]),
        "drop_pct": (float(mid[trough]) / float(mid[peak]) - 1) * 100,
        "half_recover_utc": None if recover is None else iso(day0_ms, recover),
        "before_decline_300s": {
            "bid_book": _sum(bundle["book_bid"], start - 300, start),
            "bid_window": _sum(bundle["win_bid"], start - 300, start),
            "sell": _sum(bundle["sell"], start - 300, start),
            "buy": _sum(bundle["buy"], start - 300, start),
            "bid_depth_at_start": float(bundle["depth_bid"][start]),
            "bid_depth_300s_earlier": float(bundle["depth_bid"][start - 300]),
        },
        "peak_to_trough": {
            "bid_book": _sum(bundle["book_bid"], peak, trough),
            "bid_window": _sum(bundle["win_bid"], peak, trough),
            "ask_book": _sum(bundle["book_ask"], peak, trough),
            "ask_window": _sum(bundle["win_ask"], peak, trough),
            "sell": _sum(bundle["sell"], peak, trough),
            "buy": _sum(bundle["buy"], peak, trough),
        },
        "trough_to_half_recover": None
        if recover is None
        else {
            "bid_book": _sum(bundle["book_bid"], trough, recover),
            "bid_window": _sum(bundle["win_bid"], trough, recover),
            "sell": _sum(bundle["sell"], trough, recover),
            "buy": _sum(bundle["buy"], trough, recover),
        },
        "largest_sell_buckets": sorted(finite_buckets, key=lambda row: -row["sell"])[:5],
        "largest_drop_buckets": sorted(finite_buckets, key=lambda row: row["mid_change_pct"])[:5],
        "high_sell_small_move": quiet_sell,
        "buckets": buckets,
    }


def evening_facts(bundle, day0_ms: int) -> list[dict]:
    out = []
    for stamp, payload in sorted(bundle["events"].items()):
        if payload["from_idx"] not in (76_535, 76_739, 77_245):
            continue
        t0 = payload["from_idx"]
        out.append(
            {
                "from_utc": stamp,
                "decomposition": {"bid": payload.get("bid"), "ask": payload.get("ask")},
                "levels": payload["levels"],
                "reappear": {key: value for key, value in bundle["reappear"].items() if key.endswith(f":{t0}")},
                "trades_at_second": {
                    "buy": float(bundle["buy"][t0]),
                    "sell": float(bundle["sell"][t0]),
                    "buy_n": int(bundle["buy_n"][t0]),
                    "sell_n": int(bundle["sell_n"][t0]),
                },
                "trades_prev": {"buy": float(bundle["buy"][t0 - 1]), "sell": float(bundle["sell"][t0 - 1])},
                "trades_next": {"buy": float(bundle["buy"][t0 + 1]), "sell": float(bundle["sell"][t0 + 1])},
                "price_after": {str(h): _window_stat(bundle, t0, h, True) for h in (5, 10, 30, 60, 180)},
            }
        )
    return out
