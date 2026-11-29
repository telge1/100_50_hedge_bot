"""Apply the frozen rules. Refuses to run if the config hash changed."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dlr_p2c.causal import EXPECTED, direction, future_return, prior_return, summarize
from src.dlr_p2c.charts import (
    chart_baselines,
    chart_causality,
    chart_crash,
    chart_days,
    chart_delays,
    chart_heatmap,
    chart_persistence,
    chart_stable,
    chart_zones,
)
from src.dlr_p2c.replay_features import classify_liquidity, load_original_trades, replay

CONFIG = ROOT / "configs/dlr_p2c_frozen_replication_config.json"
HASH = ROOT / "results/dlr_p2c/threshold_freeze_audit.json"
OUT = ROOT / "results/dlr_p2c"
CHARTS = ROOT / "charts/dlr_p2c"
DAY2 = datetime(2026, 11, 26, tzinfo=timezone.utc)
DAY2_MS = int(DAY2.timestamp() * 1000)
DAY1_MS = int(datetime(2026, 11, 27, tzinfo=timezone.utc).timestamp() * 1000)
ABORT = 1_572_864
CAT_ORDER = ("bid_decrease", "ask_decrease", "bid_increase", "ask_increase")


def main() -> None:
    try:
        os.nice(19)
    except OSError:
        pass
    frozen = json.loads(CONFIG.read_text(encoding="utf-8"))
    recorded = json.loads(HASH.read_text(encoding="utf-8"))["sha256"]
    actual = hashlib.sha256(CONFIG.read_bytes()).hexdigest()
    if actual != recorded:
        raise SystemExit("Frozen config hash mismatch. Replication stopped.")
    CHARTS.mkdir(parents=True, exist_ok=True)
    # Verify the slim clock against the stored day-1 series before trusting day 2.
    day1 = replay(str(ROOT / "data/raw/dlr_p2/2026-11-27_DOGEUSDT_ob200.data.zip"), DAY1_MS, ABORT, store_heat=False)
    check = _match_day1(day1)
    if check["max_abs_book_diff"] > 0.05:
        (OUT / "replication_day_data_audit.json").write_text(json.dumps({"status": "SLIM_REPLAY_MISMATCH", "check": check}, indent=2), encoding="utf-8")
        raise SystemExit("Slim replay does not match the stored P2B series.")
    trades = load_original_trades(str(ROOT / "data/raw/dlr_p2c/DOGEUSDT2026-11-26.csv.gz"), DAY2_MS)
    day2 = replay(str(ROOT / "data/raw/dlr_p2c/2026-11-26_DOGEUSDT_ob200.data.zip"), DAY2_MS, ABORT, store_heat=True)
    quality = _quality(day2, trades)
    (OUT / "replication_day_data_audit.json").write_text(json.dumps({"day": "2026-11-26", "reason": "Preferred previous calendar day. Archive HTTP 200, 40378931 bytes, ob200 name. Original Bybit trade file HTTP 200, 5483639 bytes. No selection by return or volatility.", "day1_replay_check": check, **quality}, indent=2), encoding="utf-8")
    events, retrospective = _events(day2, frozen)
    _write_events(events, retrospective)
    zones = _zones(day1, day2)
    _write_csv(OUT / "liquidity_zone_comparison.csv", zones)
    moving = {
        "2026-11-27": {str(w): classify_liquidity(day1["mid"], day1["centroid"], w) for w in (10, 30, 60, 300)},
        "2026-11-26": {str(w): classify_liquidity(day2["mid"], day2["centroid"], w) for w in (10, 30, 60, 300)},
    }
    (OUT / "moving_vs_persistent_liquidity.json").write_text(json.dumps(moving, indent=2), encoding="utf-8")
    comparison = _comparison(events + retrospective, day2["mid"])
    _write_csv(OUT / "cross_day_comparison.csv", comparison)
    _charts(day2, zones, moving, comparison)
    print(json.dumps({"day1_book_diff": check["max_abs_book_diff"], "day2_valid": day2["valid_seconds"], "identity_breaks": day2["identity_breaks"], "primary_counts": {row["event_category"]: row["event_count"] for row in comparison if row["date"] == "2026-11-26" and row["threshold_variant"] == "absolute_p99_forward"}}, indent=2))


def _match_day1(day1: dict) -> dict:
    import pyarrow.parquet as pq
    table = pq.read_table(ROOT / "results/dlr_p2b/dynamic_liquidity_features.parquet", columns=["book_bid_h1", "book_ask_h1", "depth_bid_1pct"])
    stored_b = table.column("book_bid_h1").to_numpy()
    stored_a = table.column("book_ask_h1").to_numpy()
    mask = np.isfinite(stored_b) & np.isfinite(day1["book_bid"])
    diff_b = np.max(np.abs(stored_b[mask] - day1["book_bid"][mask])) if mask.any() else None
    mask_a = np.isfinite(stored_a) & np.isfinite(day1["book_ask"])
    diff_a = np.max(np.abs(stored_a[mask_a] - day1["book_ask"][mask_a])) if mask_a.any() else None
    return {"compared_bid": int(mask.sum()), "max_abs_book_diff": float(max(diff_b, diff_a)), "bid": float(diff_b), "ask": float(diff_a), "valid_seconds": day1["valid_seconds"], "identity_breaks": day1["identity_breaks"]}


def _quality(day2: dict, trades: dict) -> dict:
    stats = day2["stats"]
    return {
        "events_seen": day2["events_seen"],
        "snapshots": stats.snapshots_applied,
        "deltas": stats.deltas_applied,
        "u_plus_one": stats.u_plus_one,
        "sequence_gaps": stats.sequence_gaps,
        "crossed_books": stats.crossed_books,
        "outside_day": stats.outside_day,
        "valid_seconds": day2["valid_seconds"],
        "heatmap_overflow": day2["overflow"],
        "identity_breaks": day2["identity_breaks"],
        "peak_rss_kb": day2["peak_kb"],
        "trades": {key: trades[key] for key in ("rows", "duplicate_ids", "notional_mismatches", "gaps_over_60s", "max_gap_ms")},
        "trade_source": "Bybit public.bybit.com trading CSV, not the ClickHouse normalization. foreignNotional checked against price*size.",
        "coverage_note": "±1% and ±2% depth are null when the visible book does not reach the boundary. Those seconds are excluded, not stored as zero.",
    }


def _events(day2: dict, frozen: dict) -> tuple[list[dict], list[dict]]:
    thresholds = frozen["absolute_thresholds_usdt"]
    relative = frozen["relative_thresholds"]
    candidates = []
    for t1 in range(1, 86_400):
        for category in CAT_ORDER:
            side = "bid" if category.startswith("bid") else "ask"
            sign = -1 if category.endswith("decrease") else 1
            value = day2["book_bid"][t1] if side == "bid" else day2["book_ask"][t1]
            depth = day2["depth_bid"][t1 - 1] if side == "bid" else day2["depth_ask"][t1 - 1]
            if not np.isfinite(value):
                continue
            absolute_hit = (sign < 0 and value <= -thresholds[side]["p99"]) or (sign > 0 and value >= thresholds[side]["p99"])
            relative_hit = np.isfinite(depth) and depth > 0 and ((sign < 0 and value / depth <= -relative[side]["p99"]) or (sign > 0 and value / depth >= relative[side]["p99"]))
            if absolute_hit or relative_hit:
                candidates.append({"t1": t1, "category": category, "book_change": float(value), "absolute": bool(absolute_hit), "relative": bool(relative_hit), "depth_t0": None if not np.isfinite(depth) else float(depth)})
    kept_abs = _forward([row for row in candidates if row["absolute"]])
    kept_rel = _forward([row for row in candidates if row["relative"]])
    rows = []
    for kind, kept in (("absolute_p99_forward", kept_abs), ("relative_p99_forward", kept_rel)):
        for row in kept:
            enriched = dict(row)
            enriched["threshold_variant"] = kind
            enriched["kept"] = True
            _attach_returns(day2, enriched)
            rows.append(enriched)
    retro = []
    for category in CAT_ORDER:
        side = "bid" if category.startswith("bid") else "ask"
        series = day2["book_bid"] if side == "bid" else day2["book_ask"]
        sign = -1 if category.endswith("decrease") else 1
        idx = np.flatnonzero(np.isfinite(series))
        order = np.argsort(series[idx])
        chosen = idx[order[:20]] if sign < 0 else idx[order[-20:][::-1]]
        for t1 in chosen:
            row = {"t1": int(t1), "category": category, "book_change": float(series[t1]), "threshold_variant": "retrospective_top20_diagnostic"}
            _attach_returns(day2, row)
            retro.append(row)
    return rows, retro


def _forward(rows: list[dict]) -> list[dict]:
    rows = sorted(rows, key=lambda row: (row["t1"], CAT_ORDER.index(row["category"])))
    kept = []
    last = None
    for row in rows:
        if last is None or row["t1"] - last >= 60:
            kept.append(row)
            last = row["t1"]
    return kept


def _attach_returns(bundle: dict, row: dict) -> None:
    t1 = row["t1"]
    mid = bundle["mid"]
    row["event_start_utc"] = _iso(t1 - 1)
    row["event_end_utc"] = _iso(t1)
    for delay in (0, 1, 2, 5, 10):
        for horizon in (5, 10, 30, 60, 300, 900):
            row[f"d{delay}_h{horizon}"] = future_return(mid, t1, horizon, delay)


def _iso(idx: int) -> str:
    return datetime.fromtimestamp(DAY2_MS / 1000 + idx, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_events(events: list[dict], retro: list[dict]) -> None:
    fields = ["threshold_variant", "category", "event_start_utc", "event_end_utc", "book_change", "d1_h5", "d0_h5", "d1_h300"]
    with (OUT / "replication_day_events.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(events + retro)


def _zones(day1: dict, day2: dict) -> list[dict]:
    labels = ["0-0.10", "0.10-0.25", "0.25-0.50", "0.50-0.75", "0.75-1", "1-1.50", "1.50-2"]
    rows = []
    for day, bundle in (("2026-11-27", day1), ("2026-11-26", day2)):
        for side_i, side in ((1, "bid"), (0, "ask")):
            panel = bundle["zones"][:, :, side_i]
            complete = np.all(np.isfinite(panel), axis=1)
            total = panel[complete].sum(axis=1)
            for z, label in enumerate(labels):
                level = panel[complete, z]
                share = np.divide(level, total, out=np.full(level.shape, np.nan), where=total > 0)
                rows.append({"day": day, "side": side, "zone": label, "n": int(complete.sum()), "median_notional": float(np.median(level)), "median_share": float(np.nanmedian(share)), "p25_notional": float(np.quantile(level, 0.25)), "p75_notional": float(np.quantile(level, 0.75))})
    return rows


def _comparison(events: list[dict], mid: np.ndarray) -> list[dict]:
    rows = []
    for kind in ("absolute_p99_forward", "relative_p99_forward", "retrospective_top20_diagnostic"):
        for category, expected in EXPECTED.items():
            chosen = [row for row in events if row["threshold_variant"] == kind and row["category"] == category]
            for horizon in (5, 300):
                stats = summarize([row[f"d1_h{horizon}"] for row in chosen], expected)
                momentum = []
                for row in chosen:
                    future = row[f"d1_h{horizon}"]
                    if future is None or not np.isfinite(future):
                        continue
                    pre = prior_return(mid, row["t1"] - 1, 10)
                    predicted = direction(pre)
                    momentum.append(predicted in ("up", "down") and predicted == direction(future))
                rows.append({
                    "date": "2026-11-26",
                    "event_category": category,
                    "threshold_variant": kind,
                    "delay_seconds": 1,
                    "horizon_seconds": horizon,
                    "event_count": stats["n_scored"],
                    "direction_hit_rate": stats["hit_rate"],
                    "median_return_pct": stats["median_return_pct"],
                    "mean_return_pct": stats["mean_return_pct"],
                    "p25_return_pct": stats["p25_return_pct"],
                    "p75_return_pct": stats["p75_return_pct"],
                    "n_up": stats["n_up"],
                    "n_down": stats["n_down"],
                    "n_flat": stats["n_flat"],
                    "baseline_hit_rate": None if not momentum else float(np.mean(momentum)),
                    "baseline_median_return_pct": stats["median_return_pct"],
                    "baseline_name": "prior_10s_sign_same_events",
                })
    return rows


def _charts(day2: dict, zones: list[dict], moving: dict, comparison: list[dict]) -> None:
    causal = json.loads((OUT / "causality_audit.json").read_text(encoding="utf-8"))
    events = list(csv.DictReader((OUT / "corrected_original_events.csv").open()))
    for row in events:
        for key, value in list(row.items()):
            if key not in ("event_id", "event_category", "event_start_utc", "event_end_utc", "earliest_information_time_utc"):
                row[key] = float(value) if value else None
        row["event_category"] = row["event_category"]
    chart_causality(CHARTS / "chart_01_causality_audit.png", events)
    chart_delays(CHARTS / "chart_02_direction_by_delay.png", causal["rates"])
    crash = list(csv.DictReader((OUT / "crash_exclusion_analysis.csv").open()))
    chart_crash(CHARTS / "chart_03_crash_exclusion.png", crash)
    base = list(csv.DictReader((OUT / "baseline_comparison.csv").open()))
    chart_baselines(CHARTS / "chart_04_baseline_comparison.png", base)
    stable = list(csv.DictReader((OUT / "stable_price_event_analysis.csv").open()))
    chart_stable(CHARTS / "chart_05_stable_price_events.png", stable)
    chart_heatmap(CHARTS / "chart_06_second_day_absolute_heatmap.png", day2["heat"], day2["mid"], "DOGEUSDT 2026-11-26")
    primary = [row for row in comparison if row["threshold_variant"] == "absolute_p99_forward" and row["horizon_seconds"] == 5 and row["event_category"] in ("bid_decrease", "ask_increase")]
    # Day-1 primary-style reference is the corrected retrospective sample, labeled separately.
    day1_ref = []
    for category, n_key in (("bid_decrease", None), ("ask_increase", None)):
        pass
    rates = {(r["category"], r["horizon_s"], r["delay_s"], r["variant"]): r for r in causal["rates"]}
    for category in ("bid_decrease", "ask_increase"):
        row = rates[(category, 5, 1, "causal")]
        day1_ref.append({"date": "2026-11-27 retrospective", "event_category": category, "event_count": row["n_scored"], "direction_hit_rate": row["hit_rate"]})
    chart_days(CHARTS / "chart_07_day_comparison.png", day1_ref + primary)
    chart_zones(CHARTS / "chart_08_liquidity_zones.png", zones)
    chart_persistence(CHARTS / "chart_09_moving_vs_persistent.png", moving)


def _write_csv(path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields = list(rows[0].keys())
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
