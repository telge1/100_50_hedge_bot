"""Audit the saved P2B events. Does not rewrite P2 or P2B outputs."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from src.dlr_p2c.causal import (
    CONTEXT_FLAT_TICKS,
    CONTEXT_LOOKBACK_S,
    CRASH_END,
    CRASH_START,
    DELAYS,
    EXPECTED,
    HORIZONS,
    PRE_WINDOWS,
    concurrent_return,
    concurrent_ticks,
    direction,
    event_inside_crash,
    forward_first_eligible,
    future_return,
    horizon_reaches_crash,
    original_p2b_return,
    price_context,
    prior_return,
    stable_group,
    summarize,
)

DAY = datetime(2026, 11, 27, tzinfo=timezone.utc)
DAY0_MS = int(DAY.timestamp() * 1000)
N = 86_400


def load_series(path: Path) -> dict:
    table = pq.read_table(
        path,
        columns=[
            "timestamp_ms",
            "mid",
            "depth_bid_1pct",
            "depth_ask_1pct",
            "buy_notional",
            "sell_notional",
            "book_bid_h1",
            "book_ask_h1",
            "window_bid_h1",
            "window_ask_h1",
        ],
    )
    return {name: table.column(name).to_numpy() for name in table.column_names}


def load_events(path: Path) -> list[dict]:
    with path.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    kept = [row for row in rows if row["decluster_kept"] == "True" and row["category"] != "both_sides"]
    for row in kept:
        stamp = datetime.strptime(row["from_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        row["t0"] = int(stamp.timestamp()) - int(DAY.timestamp())
        row["t1"] = row["t0"] + 1
        row["book_change"] = float(row["book_change"])
        row["mid_before_csv"] = float(row["mid_before"])
    return kept


def _f(row: dict, key: str) -> float | None:
    text = row.get(key)
    if text is None or text == "":
        return None
    return float(text)


def build_event_table(series: dict, events: list[dict]) -> tuple[list[dict], dict]:
    mid = series["mid"]
    rows = []
    max_orig_diff = 0.0
    for i, event in enumerate(events):
        t0 = event["t0"]
        t1 = event["t1"]
        p0 = float(mid[t0]) if 0 <= t0 < N and np.isfinite(mid[t0]) else None
        p1 = float(mid[t1]) if 0 <= t1 < N and np.isfinite(mid[t1]) else None
        row = {
            "event_id": f"p2b-{event['category']}-{event['from_utc']}",
            "event_category": event["category"],
            "event_start_utc": event["from_utc"],
            "event_end_utc": datetime.fromtimestamp(DAY0_MS / 1000 + t1, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "earliest_information_time_utc": datetime.fromtimestamp(DAY0_MS / 1000 + t1, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "information_time_note": "T1 is the first archive second that contains the finished book change. Live arrival can be later. No receive timestamp is stored.",
            "t0": t0,
            "t1": t1,
            "book_change": event["book_change"],
            "mid_before": p0,
            "mid_after": p1,
            "concurrent_return_pct": concurrent_return(mid, t0),
            "concurrent_ticks": concurrent_ticks(mid, t0),
            "price_context": price_context(mid, t0),
            "inside_crash": event_inside_crash(t0),
        }
        if p0 is not None:
            max_orig_diff = max(max_orig_diff, abs(p0 - event["mid_before_csv"]))
        for horizon in HORIZONS:
            original = original_p2b_return(mid, t0, horizon)
            corrected = future_return(mid, t1, horizon, 0)
            csv_value = _f(event, f"post_{horizon}_return_pct")
            row[f"original_return_{horizon}s"] = original
            row[f"corrected_return_{horizon}s"] = corrected
            row[f"csv_return_{horizon}s"] = csv_value
            if original is not None and csv_value is not None:
                max_orig_diff = max(max_orig_diff, abs(original - csv_value))
            for delay in DELAYS:
                row[f"delay_{delay}_return_{horizon}s"] = future_return(mid, t1, horizon, delay)
        for lookback in PRE_WINDOWS:
            row[f"prior_return_{lookback}s_at_t0"] = prior_return(mid, t0, lookback)
            row[f"prior_return_{lookback}s_at_t1"] = prior_return(mid, t1, lookback)
        row["prior_vol_60s_at_t0"] = _vol(mid, t0, 60)
        row["buy_during_event"] = _sum(series["buy_notional"], t0, t1)
        row["sell_during_event"] = _sum(series["sell_notional"], t0, t1)
        row["delta_during_event"] = row["buy_during_event"] - row["sell_during_event"]
        bid0 = _at(series["depth_bid_1pct"], t0)
        ask0 = _at(series["depth_ask_1pct"], t0)
        bid1 = _at(series["depth_bid_1pct"], t1)
        ask1 = _at(series["depth_ask_1pct"], t1)
        row["depth_bid_t0"] = bid0
        row["depth_ask_t0"] = ask0
        row["static_ratio_t0"] = None if not bid0 or not ask0 else bid0 / ask0
        row["static_imbalance_t1"] = None if not bid1 or not ask1 or bid1 + ask1 == 0 else (bid1 - ask1) / (bid1 + ask1)
        row["event_index"] = i
        rows.append(row)
    audit = {
        "events": len(rows),
        "unique_t0": len({row["t0"] for row in rows}),
        "inside_crash_14_15_15_15": sum(1 for row in rows if row["inside_crash"]),
        "max_abs_diff_vs_p2b_csv": max_orig_diff,
        "p2b_returns_reproduced": max_orig_diff < 1e-6,
        "original_reference": "P2B post_h uses mid[T0+h] / mid[T0] - 1. T0 is from_utc, one second before the book change is known.",
        "corrected_reference": "Future_Return(h) uses mid[T1+h] / mid[T1] - 1. T1 = T0 + 1.",
        "context_rule": f"10s return ending at T0. FLAT if abs(change) <= {CONTEXT_FLAT_TICKS} ticks. Fixed before scoring future returns.",
    }
    return rows, audit


def _at(values: np.ndarray, idx: int) -> float | None:
    if idx < 0 or idx >= values.size or not np.isfinite(values[idx]):
        return None
    return float(values[idx])


def _sum(values: np.ndarray, start: int, end: int) -> float:
    if start < 0:
        start = 0
    return float(np.nansum(values[start:end]))


def _vol(mid: np.ndarray, end_idx: int, lookback: int) -> float | None:
    if end_idx - lookback < 1:
        return None
    seg = mid[end_idx - lookback : end_idx + 1]
    if not np.all(np.isfinite(seg)) or np.any(seg <= 0):
        return None
    rets = np.diff(np.log(seg))
    if rets.size < 2:
        return None
    return float(np.std(rets, ddof=1))


def rate_grid(rows: list[dict]) -> list[dict]:
    out = []
    for category, expected in EXPECTED.items():
        chosen = [row for row in rows if row["event_category"] == category]
        for horizon in HORIZONS:
            for delay in DELAYS:
                key = f"delay_{delay}_return_{horizon}s" if delay else f"corrected_return_{horizon}s"
                if delay == 0:
                    key = f"corrected_return_{horizon}s"
                values = [row[key] for row in chosen]
                stats = summarize(values, expected)
                stats.update({"category": category, "horizon_s": horizon, "delay_s": delay, "variant": "causal"})
                out.append(stats)
            original = summarize([row[f"original_return_{horizon}s"] for row in chosen], expected)
            original.update({"category": category, "horizon_s": horizon, "delay_s": None, "variant": "original_p2b"})
            out.append(original)
    return out


def context_split(rows: list[dict]) -> list[dict]:
    out = []
    for category, expected in EXPECTED.items():
        for context in ("UPWARD_PRICE_CONTEXT", "DOWNWARD_PRICE_CONTEXT", "FLAT_PRICE_CONTEXT"):
            chosen = [row for row in rows if row["event_category"] == category and row["price_context"] == context]
            stats = summarize([row["corrected_return_5s"] for row in chosen], expected)
            prior = [row["prior_return_10s_at_t0"] for row in chosen]
            same = 0
            scored = 0
            for row in chosen:
                predicted = direction(row["prior_return_10s_at_t0"])
                if predicted in ("up", "down"):
                    scored += 1
                    same += int(predicted == expected)
            stats.update(
                {
                    "category": category,
                    "context": context,
                    "momentum_agrees_with_category": None if scored == 0 else same / scored,
                    "n_momentum_scored": scored,
                    "median_prior_10s": None if not prior else float(np.nanmedian(np.array(prior, dtype=float))),
                }
            )
            out.append(stats)
    return out


def stable_split(rows: list[dict]) -> list[dict]:
    out = []
    for limit_name, predicate in (
        ("unchanged", lambda ticks: ticks is not None and ticks <= 1e-6),
        ("at_most_1_tick", lambda ticks: ticks is not None and ticks <= 1 + 1e-6),
        ("at_most_2_ticks", lambda ticks: ticks is not None and ticks <= 2 + 1e-6),
    ):
        for category, expected in EXPECTED.items():
            chosen = [row for row in rows if row["event_category"] == category and predicate(row["concurrent_ticks"])]
            stats = summarize([row["corrected_return_5s"] for row in chosen], expected)
            stats.update({"group": limit_name, "category": category, "horizon_s": 5, "delay_s": 0})
            out.append(stats)
    return out


def crash_split(rows: list[dict]) -> list[dict]:
    out = []
    for horizon in (5, 300):
        slices = {
            "full_day": rows,
            "crash_only": [row for row in rows if row["inside_crash"]],
            "excluding_crash_and_horizon_overlap": [
                row for row in rows if not row["inside_crash"] and not horizon_reaches_crash(row["t1"], horizon)
            ],
        }
        for name, chosen in slices.items():
            for category, expected in EXPECTED.items():
                group = [row for row in chosen if row["event_category"] == category]
                stats = summarize([row["corrected_return_5s" if horizon == 5 else f"corrected_return_{horizon}s"] for row in group], expected)
                # fix key
                key = f"corrected_return_{horizon}s"
                stats = summarize([row[key] for row in group], expected)
                stats.update({"slice": name, "category": category, "horizon_s": horizon, "retrospective_window": True})
                out.append(stats)
    return out


def baselines(series: dict, rows: list[dict], seed: int = 20261127) -> tuple[list[dict], dict]:
    mid = series["mid"]
    book_bid = series["book_bid_h1"]
    book_ask = series["book_ask_h1"]
    out = []
    # A unconditional, decision index = every valid second used as T1
    valid = np.flatnonzero(np.isfinite(mid))
    base_values = [future_return(mid, int(t1), 5, 0) for t1 in valid[::1] if int(t1) + 5 < N]
    # subsample would bias; full day is 86k and cheap
    uncond = summarize(base_values, "down")
    uncond["note"] = "Hit rate here is the share of DOWN moves, the direction H1 expects. It is not a model."
    uncond["baseline"] = "A_unconditional_down"
    out.append(uncond)
    uncond_up = summarize(base_values, "up")
    uncond_up["baseline"] = "A_unconditional_up"
    out.append(uncond_up)

    def score_rule(name: str, predictions: list[str], futures: list[float | None]) -> dict:
        paired_f = []
        hits = 0
        scored = 0
        for pred, fut in zip(predictions, futures):
            actual = direction(fut)
            if pred not in ("up", "down") or actual == "invalid":
                continue
            scored += 1
            hits += int(pred == actual)
            paired_f.append(fut if actual != "invalid" else None)
        return {
            "baseline": name,
            "n_scored": scored,
            "n_hits": hits,
            "hit_rate": None if scored == 0 else hits / scored,
            "n_events": len(futures),
        }

    for delay in (0, 1):
        futures = [future_return(mid, row["t1"], 5, delay) for row in rows]
        for lookback in (5, 10, 30, 60):
            preds = []
            for row in rows:
                decision = row["t1"] + delay
                preds.append(direction(prior_return(mid, decision, lookback)))
            item = score_rule(f"B_momentum_{lookback}s_delay_{delay}", preds, futures)
            item["delay_s"] = delay
            out.append(item)
        conc = [direction(row["concurrent_return_pct"]) for row in rows]
        item = score_rule(f"C_concurrent_delay_{delay}", conc, futures)
        item["delay_s"] = delay
        out.append(item)
        flow = []
        for row in rows:
            delta = row["buy_during_event"] - row["sell_during_event"]
            flow.append("up" if delta > 0 else "down" if delta < 0 else "flat")
        item = score_rule(f"D_trade_delta_delay_{delay}", flow, futures)
        item["delay_s"] = delay
        item["note"] = "Sign of buy minus sell during [T0, T1). Known at T1 from the normalized trades."
        out.append(item)
        imb = []
        for row in rows:
            value = row["static_imbalance_t1"]
            imb.append("up" if value is not None and value > 0 else "down" if value is not None and value < 0 else "flat")
        item = score_rule(f"E_static_imbalance_delay_{delay}", imb, futures)
        item["delay_s"] = delay
        out.append(item)
        book = []
        for row in rows:
            book.append(EXPECTED[row["event_category"]])
        item = score_rule(f"F_book_change_category_delay_{delay}", book, futures)
        item["delay_s"] = delay
        out.append(item)

    match = _match_controls(series, rows, seed)
    return out, match


def _match_controls(series: dict, rows: list[dict], seed: int) -> dict:
    rng = np.random.default_rng(seed)
    mid = series["mid"]
    book = np.maximum(np.abs(series["book_bid_h1"]), np.abs(series["book_ask_h1"]))
    finite = book[np.isfinite(book)]
    p95 = float(np.quantile(finite, 0.95))
    buy = series["buy_notional"]
    sell = series["sell_notional"]
    used = set()
    matched = []
    unmatched = []
    order = rng.permutation(len(rows))
    for pos in order:
        row = rows[int(pos)]
        t0 = row["t0"]
        target_prior = row["prior_return_10s_at_t0"]
        target_vol = row["prior_vol_60s_at_t0"]
        target_flow = (row["buy_during_event"] + row["sell_during_event"])
        hour = t0 // 3600
        best = None
        best_dist = None
        # Search a deterministic stride so this stays cheap.
        for candidate in range(120, N - 10, 7):
            if candidate in used or abs(candidate - t0) < 120:
                continue
            if not np.isfinite(book[candidate]) or book[candidate] >= p95:
                continue
            if abs((candidate // 3600) - hour) > 1:
                continue
            prior = prior_return(mid, candidate, 10)
            vol = _vol(mid, candidate, 60)
            if prior is None or target_prior is None or vol is None or target_vol is None:
                continue
            if abs(prior - target_prior) > 0.05:
                continue
            if target_vol > 0 and not (0.5 <= vol / target_vol <= 2):
                continue
            flow = float(np.nansum(buy[candidate - 10 : candidate] + sell[candidate - 10 : candidate]))
            if target_flow > 1000 and flow > 0 and not (1 / 3 <= flow / target_flow <= 3):
                continue
            if target_flow <= 1000 and flow > 3000:
                continue
            dist = abs(prior - target_prior) + abs(np.log((vol + 1e-12) / (target_vol + 1e-12)))
            if best_dist is None or dist < best_dist:
                best = candidate
                best_dist = dist
        if best is None:
            unmatched.append(row["event_id"])
            continue
        used.add(best)
        fut = future_return(mid, best, 5, 0)
        matched.append({"event_id": row["event_id"], "control_t1": best, "future_5s": fut, "category": row["event_category"]})
    by_cat = []
    for category, expected in EXPECTED.items():
        group = [item["future_5s"] for item in matched if item["category"] == category]
        stats = summarize(group, expected)
        stats.update({"baseline": "G_matched_controls", "category": category, "n_unmatched_total": len(unmatched)})
        by_cat.append(stats)
    return {
        "seed": seed,
        "p95_abs_book_change_either_side": p95,
        "tolerances": {
            "prior_10s_abs_diff_pct": 0.05,
            "vol_ratio": [0.5, 2],
            "hour_tolerance": 1,
            "min_separation_s": 120,
            "stride_s": 7,
            "control_book_change_below": "P95 of max(abs bid, abs ask)",
        },
        "n_matched": len(matched),
        "n_unmatched": len(unmatched),
        "unmatched_ids": unmatched,
        "by_category": by_cat,
        "spread_not_available": "Best bid/ask were not stored in the P2B feature parquet, so spread was not a matching feature.",
    }


def overlap_audit(rows: list[dict]) -> dict:
    times = sorted(row["t0"] for row in rows)
    unique = len(set(times))
    same_time = {}
    for row in rows:
        same_time.setdefault(row["t0"], []).append(row["event_category"])
    duplicates = {str(k): v for k, v in same_time.items() if len(v) > 1}
    # V2/V3 on the retrospective pool, forward in time. Category order is fixed.
    pool = sorted(rows, key=lambda row: (row["t1"], row["event_category"]))
    v2_times = []
    v2_ids = []
    for row in pool:
        if not v2_times or row["t1"] - v2_times[-1] >= 60:
            v2_times.append(row["t1"])
            v2_ids.append(row["event_id"])
    v3 = {}
    for horizon in (5, 60, 300):
        kept = []
        ids = []
        for row in pool:
            if not kept or row["t1"] - kept[-1] >= horizon:
                kept.append(row["t1"])
                ids.append(row["event_id"])
        v3[str(horizon)] = {"n": len(ids), "ids": ids}
    flags = forward_first_eligible([row["t1"] for row in pool], 60)
    return {
        "v1_existing_within_category_60s": len(rows),
        "unique_timestamps": unique,
        "same_timestamp_multiple_categories": duplicates,
        "v2_forward_cross_category_60s": {"n": len(v2_ids), "ids": v2_ids, "rule": "Walk the retrospective top-20 pool in time. Keep the first eligible category. Gap 60s. No return and no magnitude."},
        "v2_flag_count": int(sum(flags)),
        "v3_nonoverlapping_forward": v3,
        "dependence_note": "These observations share the same day and often the same selloff. They are not independent Bernoulli trials. No binomial confidence interval is reported as if they were.",
    }


def threshold_values(series: dict) -> dict:
    out = {"absolute_usdt": {}, "relative": {}}
    for side, book_key, depth_key in (
        ("bid", "book_bid_h1", "depth_bid_1pct"),
        ("ask", "book_ask_h1", "depth_ask_1pct"),
    ):
        book = series[book_key]
        finite = book[np.isfinite(book)]
        abs_q = {name: float(np.quantile(np.abs(finite), q)) for name, q in (("p95", 0.95), ("p99", 0.99), ("p99_5", 0.995))}
        out["absolute_usdt"][side] = {"n": int(finite.size), **abs_q}
        depth_prev = series[depth_key][:-1]
        change = book[1:]
        mask = np.isfinite(depth_prev) & np.isfinite(change) & (depth_prev > 0)
        rel = np.abs(change[mask] / depth_prev[mask])
        out["relative"][side] = {
            "n": int(rel.size),
            "definition": "abs(Book_Change at T1) / depth of the same side at T0. T0 depth is known before the change.",
            "p95": float(np.quantile(rel, 0.95)),
            "p99": float(np.quantile(rel, 0.99)),
            "p99_5": float(np.quantile(rel, 0.995)),
        }
    return out


def sample_paths(series: dict, rows: list[dict], k: int = 8) -> list[dict]:
    mid = series["mid"]
    picked = rows[:k]
    out = []
    for row in picked:
        t1 = row["t1"]
        points = {"T0": _at(mid, row["t0"]), "T1": _at(mid, t1)}
        for delay in DELAYS:
            points[f"T1_plus_{delay}s"] = _at(mid, t1 + delay)
        for horizon in HORIZONS:
            points[f"T1_plus_{horizon}s"] = _at(mid, t1 + horizon)
        out.append({"event_id": row["event_id"], "category": row["event_category"], "mids": points})
    return out
