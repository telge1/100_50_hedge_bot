"""DLR-P2B one-day forensics. Reuses the DLR-P2 book. Writes only under ob_forschungsarbeiten."""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from src.dlr_p2b.charts import save_crash, save_evening, save_fixed, save_heatmap, save_largest, save_response, save_zones, _scale
from src.dlr_p2b.pass_day import EVENT_FROM, HORIZONS, load_trades, rss_kb, stream_day
from src.dlr_p2b.summarize import (
    attach_paths,
    crash_facts,
    evening_facts,
    iso,
    largest_events,
    persistence_rows,
    response_summary,
    share,
    zone_table,
)

DAY0 = datetime(2026, 11, 27, tzinfo=timezone.utc)
DAY0_MS = int(DAY0.timestamp() * 1000)
ZIP = ROOT / "data/raw/dlr_p2/2026-11-27_DOGEUSDT_ob200.data.zip"
TRADES = ROOT / "data/processed/dlr_p2/dogeusdt_trades_2026-11-27.csv"
P2_PARQUET = ROOT / "results/dlr_p2/liquidity_resistance_1s.parquet"
P2A = ROOT / "audits/dlr_p2a_raw_data_verification/07_liquidity_jump_audit.json"
OUT = ROOT / "results/dlr_p2b"
CHARTS = ROOT / "charts/dlr_p2b"
ABORT_KB = 1_572_864


def main() -> int:
    try:
        os.nice(19)
    except OSError:
        pass
    OUT.mkdir(parents=True, exist_ok=True)
    CHARTS.mkdir(parents=True, exist_ok=True)
    started = time.time()
    peak = rss_kb()
    tests_ok, test_text = _tests()
    (OUT / "test_results.txt").write_text(test_text, encoding="utf-8")
    if not tests_ok:
        _write_status("DLR_P2B_INCOMPLETE", "Unit tests failed before the day pass.", peak, started)
        return 1
    trades = load_trades(TRADES, DAY0_MS)
    try:
        bundle = stream_day(ZIP, DAY0_MS, trades, ABORT_KB)
    except MemoryError as exc:
        _write_status("DLR_P2B_RESOURCE_LIMIT_REACHED", str(exc), rss_kb(), started)
        return 2
    bundle["buy"] = trades["buy"]
    bundle["sell"] = trades["sell"]
    bundle["buy_n"] = trades["buy_n"]
    bundle["sell_n"] = trades["sell_n"]
    peak = max(peak, bundle["peak_kb"], rss_kb())
    compare = _compare_p2(bundle)
    events = _verify_events(bundle)
    (OUT / "verified_event_reproduction.json").write_text(json.dumps(events, indent=2), encoding="utf-8")
    (OUT / "window_shift_decomposition_audit.json").write_text(
        json.dumps(
            {
                "convention": "Total = R(B1,W1)-R(B0,W0); Window = R(B0,W1)-R(B0,W0); Book = R(B1,W1)-R(B0,W1)",
                "note": "This order is an exact additive split. It is not the only way to assign effects that happen in the same second. The P2A window_shift_usdt field uses a different split and is not expected to match.",
                "identity_breaks": bundle["identity_breaks"],
                "p2_compare": compare,
                "events": events["rows"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    if compare["max_abs_diff_usdt"] > 0.05 or not events["all_match"]:
        status = "DLR_P2B_RECONSTRUCTION_MISMATCH" if compare["max_abs_diff_usdt"] > 0.05 else "DLR_P2B_DECOMPOSITION_MISMATCH"
        _write_status(status, "Stopped before interpretation because a verified total did not match.", peak, started, extra={"compare": compare, "events": events})
        return 3
    if bundle["identity_breaks"]:
        _write_status("DLR_P2B_DECOMPOSITION_MISMATCH", "Additive identity failed.", peak, started)
        return 3
    _write_products(bundle, trades, compare, events, peak, started)
    return 0


def _tests() -> tuple[bool, str]:
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromName("tests.dlr_p2b.test_decomposition"))
    suite.addTests(loader.loadTestsFromName("tests.dlr_p2.test_replay"))
    from io import StringIO

    buffer = StringIO()
    result = unittest.TextTestRunner(stream=buffer, verbosity=2).run(suite)
    return result.wasSuccessful(), buffer.getvalue()


def _compare_p2(bundle) -> dict:
    table = pq.read_table(P2_PARQUET, columns=["timestamp_ms", "resistance_up_100", "resistance_down_100"])
    ts = table.column("timestamp_ms").to_numpy()
    idx = ((ts - DAY0_MS) // 1000).astype(int)
    up = table.column("resistance_up_100").to_numpy()
    down = table.column("resistance_down_100").to_numpy()
    ask_diff = np.full(len(idx), np.nan)
    bid_diff = np.full(len(idx), np.nan)
    for i, sec in enumerate(idx):
        if 0 <= sec < 86_400 and up[i] is not None and np.isfinite(bundle["depth_ask"][sec]):
            ask_diff[i] = abs(float(up[i]) - bundle["depth_ask"][sec])
        if 0 <= sec < 86_400 and down[i] is not None and np.isfinite(bundle["depth_bid"][sec]):
            bid_diff[i] = abs(float(down[i]) - bundle["depth_bid"][sec])
    both = np.concatenate([ask_diff[np.isfinite(ask_diff)], bid_diff[np.isfinite(bid_diff)]])
    snap = bundle["first_snapshot"]
    return {
        "compared": int(both.size),
        "max_abs_diff_usdt": float(both.max()) if both.size else None,
        "mismatch_over_0_01": int(np.sum(both > 0.01)),
        "first_snapshot_ask_100": None if snap is None else snap["ask_100"]["a"],
        "valid_seconds": bundle["valid_seconds"],
        "events_seen": bundle["events_seen"],
        "outside_day": bundle["stats"].outside_day,
        "sequence_gaps": bundle["stats"].sequence_gaps,
        "u_plus_one": bundle["stats"].u_plus_one,
        "heatmap_tick_overflow": bundle["overflow"],
    }


def _verify_events(bundle) -> dict:
    payload = json.loads(P2A.read_text(encoding="utf-8"))
    rows = []
    all_match = True
    for event in payload["events"]:
        key = event["from_utc"].replace("+00:00", "Z")
        got = bundle["events"].get(key)
        row = {"from_utc": key, "captured": got is not None}
        for side, source in (("ask", "independent_ask"), ("bid", "independent_bid")):
            expected = float(event[source]["change_usdt"])
            actual = None if got is None else got[side]["total"]
            diff = None if actual is None else abs(actual - expected)
            if diff is None or diff > 0.05:
                all_match = False
            row[side] = {
                "p2a_total": expected,
                "p2b_total": actual,
                "abs_diff": diff,
                "p2b_window_shift": None if got is None else got[side]["window_shift"],
                "p2b_book_change": None if got is None else got[side]["book_change"],
                "p2a_window_shift_other_convention": float(event[source]["window_shift_usdt"]),
                "old_mid": None if got is None else got[side]["old_mid"],
                "new_mid": None if got is None else got[side]["new_mid"],
                "old_limit": None if got is None else got[side]["old_limit"],
                "new_limit": None if got is None else got[side]["new_limit"],
                "levels": [] if got is None else [item for item in got["levels"] if item["side"] == side][:8],
            }
        rows.append(row)
    missing = [stamp for stamp in EVENT_FROM.values() if stamp not in bundle["events"]]
    return {"all_match": all_match and not missing, "missing": missing, "rows": rows}


def _write_products(bundle, trades, compare, events, peak, started) -> None:
    zone_rows = zone_table(bundle)
    kept, persist_summary = persistence_rows(bundle, DAY0_MS)
    raw_events, percentiles = largest_events(bundle, DAY0_MS)
    enriched = attach_paths(bundle, raw_events)
    response = response_summary(enriched)
    crash = crash_facts(bundle, DAY0_MS)
    evening = evening_facts(bundle, DAY0_MS)
    _parquet_dynamic(bundle)
    _parquet_zones(bundle)
    pq.write_table(pa.Table.from_pylist(bundle["fixed_rows"]), OUT / "fixed_price_depth.parquet", compression="zstd")
    pq.write_table(pa.Table.from_pylist(kept), OUT / "liquidity_persistence_events.parquet", compression="zstd")
    _write_event_csv(enriched)
    (OUT / "crash_forensics.json").write_text(json.dumps(crash, indent=2), encoding="utf-8")
    (OUT / "evening_event_forensics.json").write_text(json.dumps(evening, indent=2), encoding="utf-8")
    scales = _scale([bundle["heat_full"], bundle["heat"]["crash"], bundle["heat"]["detail"], bundle["heat"]["evening"], bundle["heat"]["calm"]])
    save_heatmap(CHARTS / "chart_01_full_day_absolute_heatmap.png", bundle["heat_full"], 0, DAY0_MS, bundle["mid"], bundle["best_bid"], bundle["best_ask"], bundle["far_bid"], bundle["far_ask"], "DOGEUSDT 2026-11-27, Buchsnapshot alle 30 s", scales, False, 30)
    save_crash(CHARTS / "chart_02_crash_forensics.png", bundle, DAY0_MS, scales)
    save_fixed(CHARTS / "chart_03_fixed_vs_relative_depth.png", bundle["fixed_rows"], bundle, DAY0_MS)
    save_zones(CHARTS / "chart_04_liquidity_zone_dynamics.png", bundle, DAY0_MS)
    save_evening(CHARTS / "chart_05_evening_liquidity_events.png", bundle, DAY0_MS, scales)
    save_largest(CHARTS / "chart_06_largest_book_change_events.png", enriched, DAY0_MS, bundle["mid"])
    save_response(CHARTS / "chart_07_exploratory_event_response.png", response)
    for name, start, title in (
        ("crash", 51_300, "14:15–15:15, jede Sekunde"),
        ("detail", 52_200, "14:30–14:45, jede Sekunde"),
        ("evening", 76_500, "21:15–21:30, jede Sekunde"),
        ("calm", 69_300, "19:15–19:30, jede Sekunde"),
    ):
        save_heatmap(
            CHARTS / f"heatmap_{name}.png",
            bundle["heat"][name],
            start,
            DAY0_MS,
            bundle["mid"],
            bundle["best_bid"],
            bundle["best_ask"],
            bundle["far_bid"],
            bundle["far_ask"],
            title,
            scales,
            True,
        )
    summary = {
        "status": "DLR_P2B_FORENSICS_PASS_WITH_LIMITATIONS",
        "compare": compare,
        "events_match": events["all_match"],
        "share_bid_1pct": share(bundle["win_bid"], bundle["book_bid"]),
        "share_ask_1pct": share(bundle["win_ask"], bundle["book_ask"]),
        "zones": zone_rows,
        "percentiles": percentiles,
        "response": response,
        "persistence": {
            "level_second_p95_usdt": persist_summary["level_second_p95_usdt"],
            "level_second_p99_usdt": persist_summary["level_second_p99_usdt"],
            "top10": persist_summary["top10"],
            "clusters_above_p99": persist_summary["clusters_above_p99"],
        },
        "crash_headline": {key: crash[key] for key in crash if key != "buckets"},
        "trade_gaps_over_60s": [
            {"from": iso(DAY0_MS, (gap["from_ms"] - DAY0_MS) // 1000), "gap_ms": gap["gap_ms"]}
            for gap in trades["gaps_over_60s"]
        ],
        "trade_rows": trades["rows"],
        "limitations": [
            "Public trades are the normalized ClickHouse export, not raw Bybit payloads.",
            "Level-2 quantities are aggregated. A decrease is not a cancellation.",
            "One day, retrospectively chosen windows. No forecast claim.",
            "Full ±2 percent coverage on this day follows from 200 levels at this price.",
        ],
    }
    (OUT / "dlr_p2b_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (OUT / "exploratory_response_summary.json").write_text(json.dumps(response, indent=2), encoding="utf-8")
    elapsed = time.time() - started
    artifacts = _artifact_bytes()
    (OUT / "resource_usage.json").write_text(
        json.dumps(
            {
                "elapsed_s": elapsed,
                "peak_rss_kb": peak,
                "peak_rss_gib": peak / 1024 / 1024,
                "hard_limit_kib": ABORT_KB,
                "artifact_bytes": artifacts,
                "heatmap": "SNAPSHOT_AT_BIN_START. Full day uses the book at each 30 s boundary. Detail windows use every second. A bin is not an average.",
                "nice": 19,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(json.dumps({"status": summary["status"], "elapsed_s": elapsed, "peak_rss_kb": peak, "share_bid": summary["share_bid_1pct"], "crash": summary["crash_headline"]["peak_utc"]}, indent=2))


def _parquet_dynamic(bundle) -> None:
    data = {
        "timestamp_ms": pa.array(DAY0_MS + np.arange(86_400) * 1000),
        "mid": pa.array(bundle["mid"]),
        "depth_bid_1pct": pa.array(bundle["depth_bid"]),
        "depth_ask_1pct": pa.array(bundle["depth_ask"]),
        "buy_notional": pa.array(bundle["buy"]),
        "sell_notional": pa.array(bundle["sell"]),
    }
    for h_i, horizon in enumerate(HORIZONS):
        for side_i, side in ((1, "bid"), (0, "ask")):
            prefix = f"{side}_h{horizon}"
            data[f"window_{prefix}"] = pa.array(bundle["h_win"][:, h_i, side_i])
            data[f"book_{prefix}"] = pa.array(bundle["h_book"][:, h_i, side_i])
            data[f"pos_{prefix}"] = pa.array(bundle["h_pos"][:, h_i, side_i])
            data[f"neg_{prefix}"] = pa.array(bundle["h_neg"][:, h_i, side_i])
            book = bundle["h_book"][:, h_i, side_i]
            pos = bundle["h_pos"][:, h_i, side_i]
            neg = bundle["h_neg"][:, h_i, side_i]
            unchanged = bundle["h_unchanged"][:, h_i, side_i]
            depth = bundle["depth_bid"] if side == "bid" else bundle["depth_ask"]
            gross = pos + np.abs(neg)
            data[f"net_{prefix}"] = pa.array(pos + neg)
            data[f"churn_{prefix}"] = pa.array(np.divide(gross, depth, out=np.full_like(gross, np.nan), where=np.isfinite(depth) & (depth > 0)))
            denom = unchanged + gross
            data[f"stability_{prefix}"] = pa.array(np.divide(unchanged, denom, out=np.full_like(denom, np.nan), where=np.isfinite(denom) & (denom > 0)))
            data[f"book_change_check_{prefix}"] = pa.array(book)
    pq.write_table(pa.table(data), OUT / "dynamic_liquidity_features.parquet", compression="zstd")


def _parquet_zones(bundle) -> None:
    data = {"timestamp_ms": pa.array(DAY0_MS + np.arange(86_400) * 1000)}
    for zone in range(7):
        for side_i, side in ((1, "bid"), (0, "ask")):
            prefix = f"{side}_z{zone}"
            data[f"notional_{prefix}"] = pa.array(bundle["zone_notional"][:, zone, side_i])
            data[f"window_{prefix}"] = pa.array(bundle["zone_window"][:, zone, side_i])
            data[f"book_{prefix}"] = pa.array(bundle["zone_book"][:, zone, side_i])
            data[f"pos_{prefix}"] = pa.array(bundle["zone_pos"][:, zone, side_i])
            data[f"neg_{prefix}"] = pa.array(bundle["zone_neg"][:, zone, side_i])
    pq.write_table(pa.table(data), OUT / "liquidity_zone_features.parquet", compression="zstd")


def _write_event_csv(rows: list[dict]) -> None:
    fieldnames = [
        "category",
        "from_utc",
        "book_change",
        "window_shift",
        "mid_before",
        "decluster_kept",
        "pre_300_return_pct",
        "pre_60_return_pct",
        "pre_30_return_pct",
        "pre_10_return_pct",
        "pre_5_return_pct",
        "post_5_return_pct",
        "post_10_return_pct",
        "post_30_return_pct",
        "post_60_return_pct",
        "post_300_return_pct",
        "post_900_return_pct",
        "post_60_buy",
        "post_60_sell",
        "post_60_max_up_pct",
        "post_60_max_down_pct",
    ]
    with (OUT / "largest_liquidity_events.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            flat = {name: row.get(name) for name in fieldnames[:6]}
            for key, target in (
                ("pre_300", "pre_300_return_pct"),
                ("pre_60", "pre_60_return_pct"),
                ("pre_30", "pre_30_return_pct"),
                ("pre_10", "pre_10_return_pct"),
                ("pre_5", "pre_5_return_pct"),
                ("post_5", "post_5_return_pct"),
                ("post_10", "post_10_return_pct"),
                ("post_30", "post_30_return_pct"),
                ("post_60", "post_60_return_pct"),
                ("post_300", "post_300_return_pct"),
                ("post_900", "post_900_return_pct"),
            ):
                block = row.get(key) or {}
                flat[target] = block.get("return_pct")
            post60 = row.get("post_60") or {}
            flat["post_60_buy"] = post60.get("buy_notional")
            flat["post_60_sell"] = post60.get("sell_notional")
            flat["post_60_max_up_pct"] = post60.get("max_up_pct")
            flat["post_60_max_down_pct"] = post60.get("max_down_pct")
            writer.writerow(flat)
    with (OUT / "exploratory_event_response.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            if not row["decluster_kept"] or row["category"] == "both_sides":
                continue
            flat = {name: row.get(name) for name in fieldnames[:6]}
            for key, target in (
                ("pre_300", "pre_300_return_pct"),
                ("pre_60", "pre_60_return_pct"),
                ("pre_30", "pre_30_return_pct"),
                ("pre_10", "pre_10_return_pct"),
                ("pre_5", "pre_5_return_pct"),
                ("post_5", "post_5_return_pct"),
                ("post_10", "post_10_return_pct"),
                ("post_30", "post_30_return_pct"),
                ("post_60", "post_60_return_pct"),
                ("post_300", "post_300_return_pct"),
                ("post_900", "post_900_return_pct"),
            ):
                block = row.get(key) or {}
                flat[target] = block.get("return_pct")
            post60 = row.get("post_60") or {}
            flat["post_60_buy"] = post60.get("buy_notional")
            flat["post_60_sell"] = post60.get("sell_notional")
            flat["post_60_max_up_pct"] = post60.get("max_up_pct")
            flat["post_60_max_down_pct"] = post60.get("max_down_pct")
            writer.writerow(flat)


def _artifact_bytes() -> int:
    total = 0
    for folder in (OUT, CHARTS):
        for path in folder.rglob("*"):
            if path.is_file():
                total += path.stat().st_size
    return total


def _write_status(status: str, reason: str, peak: int, started: float, extra: dict | None = None) -> None:
    payload = {"status": status, "reason": reason, "peak_rss_kb": peak, "elapsed_s": time.time() - started}
    if extra:
        payload.update(extra)
    (OUT / "dlr_p2b_summary.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({"status": status, "reason": reason}, indent=2))


if __name__ == "__main__":
    sys.exit(main())
