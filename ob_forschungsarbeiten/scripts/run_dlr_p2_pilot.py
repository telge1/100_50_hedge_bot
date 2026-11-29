"""One-day DOGEUSDT reconstruction. Streaming, low priority, no production writes."""

from __future__ import annotations

import csv
import json
import os
import resource
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dlr_p2.charts import save_chart_a, save_chart_b, save_chart_c, save_chart_d
from src.dlr_p2.conventions import DISTANCES
from src.dlr_p2.parse import iter_archive
from src.dlr_p2.replay import replay_events

DAY = datetime(2026, 11, 27, tzinfo=timezone.utc)
DAY0_MS = int(DAY.timestamp() * 1000)
DAY1_MS = DAY0_MS + 86_400_000
RSS_LIMIT_KB = int(1.5 * 1024 * 1024)
KEYS = [key for key, _dist in DISTANCES]
DIST_PCT = [0.10, 0.25, 0.50, 0.75, 1.00, 1.50, 2.00]


def rss_kb() -> int:
    with open("/proc/self/status", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    return 0


def main() -> None:
    try:
        os.nice(19)
    except OSError:
        pass
    started = time.perf_counter()
    peak = {"kb": 0}

    def guard(n_events: int) -> None:
        current = rss_kb()
        if current > peak["kb"]:
            peak["kb"] = current
        if n_events % 200_000 == 0:
            print(f"events={n_events} rss_kb={current}", flush=True)
        if current > RSS_LIMIT_KB:
            raise MemoryError(f"RSS {current} kB after {n_events} events")

    zip_path = ROOT / "data/raw/dlr_p2/2026-11-27_DOGEUSDT_ob200.data.zip"
    trade_path = ROOT / "data/processed/dlr_p2/dogeusdt_trades_2026-11-27.csv"
    try:
        rows, meta = replay_events(iter_archive(zip_path), DAY0_MS, DAY1_MS, on_event=guard)
    except MemoryError as exc:
        payload = {
            "status": "DLR_P2_RESOURCE_LIMIT_REACHED",
            "error": str(exc),
            "peak_rss_kb": peak["kb"],
        }
        out = ROOT / "results/dlr_p2/dlr_p2_summary.json"
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        raise SystemExit(2) from exc
    guard(meta["events_seen"])
    if len(rows) != 86_400:
        raise RuntimeError(f"expected 86400 seconds, got {len(rows)}")
    trades = attach_trades(rows, trade_path)
    write_parquet(rows)
    coverage, distribution = write_coverage(rows)
    windows = choose_windows(rows)
    write_charts(rows, coverage, windows)
    elapsed = time.perf_counter() - started
    peak["kb"] = max(peak["kb"], rss_kb(), resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    write_reports(rows, meta, trades, coverage, distribution, windows, elapsed, peak["kb"])


def attach_trades(rows: list[dict], path: Path) -> dict:
    buy = [Decimal(0)] * 86_400
    sell = [Decimal(0)] * 86_400
    buy_n = [0] * 86_400
    sell_n = [0] * 86_400
    ids: set[str] = set()
    dup = 0
    n = 0
    bad_side = 0
    bad_notional = 0
    stamps: list[int] = []
    first = None
    last = None
    with path.open(newline="") as handle:
        for rec in csv.DictReader(handle):
            n += 1
            trade_id = rec["trade_id"]
            if trade_id in ids:
                dup += 1
            else:
                ids.add(trade_id)
            stamp = datetime.strptime(rec["ts"], "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=timezone.utc)
            ms = int(stamp.timestamp() * 1000)
            stamps.append(ms)
            if first is None or ms < first:
                first = ms
            if last is None or ms > last:
                last = ms
            price = Decimal(rec["price"])
            size = Decimal(rec["size"])
            notional = Decimal(rec["notional"])
            if abs(price * size - notional) > Decimal("0.0000001"):
                bad_notional += 1
            idx = (ms - DAY0_MS) // 1000
            if not 0 <= idx < 86_400:
                continue
            side = rec["side"]
            if side == "Buy":
                buy[idx] += notional
                buy_n[idx] += 1
            elif side == "Sell":
                sell[idx] += notional
                sell_n[idx] += 1
            else:
                bad_side += 1
    stamps.sort()
    max_gap = 0
    gaps_over_60s = 0
    gap_details = []
    for prev, cur in zip(stamps, stamps[1:]):
        gap = cur - prev
        if gap > max_gap:
            max_gap = gap
        if gap > 60_000:
            gaps_over_60s += 1
            gap_details.append(
                {
                    "from_utc": datetime.fromtimestamp(prev / 1000, timezone.utc).isoformat(),
                    "to_utc": datetime.fromtimestamp(cur / 1000, timezone.utc).isoformat(),
                    "gap_ms": gap,
                }
            )
    trade_seconds = 0
    trade_on_invalid = 0
    for i, row in enumerate(rows):
        b = float(buy[i])
        s = float(sell[i])
        row["aggressive_buy_notional"] = b
        row["aggressive_sell_notional"] = s
        row["total_notional"] = b + s
        row["delta_notional"] = b - s
        row["trade_count"] = buy_n[i] + sell_n[i]
        row["buy_trade_count"] = buy_n[i]
        row["sell_trade_count"] = sell_n[i]
        if row["trade_count"]:
            trade_seconds += 1
            if not row["book_valid"]:
                trade_on_invalid += 1
    return {
        "source": "orderbook_analysis.public_trades_canonical",
        "read_only": True,
        "rows": n,
        "unique_trade_id": len(ids),
        "duplicate_trade_id": dup,
        "bad_side": bad_side,
        "notional_mismatches": bad_notional,
        "first_trade_ms": first,
        "last_trade_ms": last,
        "max_gap_ms": max_gap,
        "gaps_over_60s": gaps_over_60s,
        "gaps_over_60s_detail": gap_details,
        "seconds_with_trades": trade_seconds,
        "trade_seconds_on_invalid_book": trade_on_invalid,
        "taker_side": "Buy = aggressive buy, Sell = aggressive sell",
        "join": "trades with trade_ts in [T, T+1s) on the row whose book is the state at T",
    }


def write_parquet(rows: list[dict]) -> None:
    table = pa.Table.from_pylist(rows)
    out = ROOT / "results/dlr_p2/liquidity_resistance_1s.parquet"
    pq.write_table(table, out, compression="zstd")


def write_coverage(rows: list[dict]) -> tuple[list[dict], dict]:
    valid = np.array([row["book_valid"] for row in rows])
    n_valid = int(valid.sum())
    n_invalid = int((~valid).sum())
    lines = []
    distribution = {"valid_seconds": n_valid, "invalid_seconds": n_invalid, "distances": {}}
    bid_span = np.array([np.nan if row["bid_span_pct"] is None else row["bid_span_pct"] for row in rows], dtype=float)
    ask_span = np.array([np.nan if row["ask_span_pct"] is None else row["ask_span_pct"] for row in rows], dtype=float)
    distribution["bid_span_pct"] = _pct_stats(bid_span[valid])
    distribution["ask_span_pct"] = _pct_stats(ask_span[valid])
    for key, pct in zip(KEYS, DIST_PCT):
        bid_cover = np.array([bool(row[f"cover_bid_{key}"]) and row["book_valid"] for row in rows])
        ask_cover = np.array([bool(row[f"cover_ask_{key}"]) and row["book_valid"] for row in rows])
        both = bid_cover & ask_cover
        lines.append(
            {
                "distance_pct": pct,
                "bid_coverage_pct": _share(bid_cover, n_valid),
                "ask_coverage_pct": _share(ask_cover, n_valid),
                "both_sides_coverage_pct": _share(both, n_valid),
                "valid_samples": n_valid,
                "invalid_samples": n_invalid,
            }
        )
        distribution["distances"][f"{pct:.2f}"] = {
            "longest_insufficient_bid_seconds": _longest_false(valid, bid_cover),
            "longest_insufficient_ask_seconds": _longest_false(valid, ask_cover),
            "longest_insufficient_both_seconds": _longest_false(valid, both),
        }
    out = ROOT / "results/dlr_p2/depth_coverage_summary.csv"
    with out.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(lines[0]))
        writer.writeheader()
        writer.writerows(lines)
    (ROOT / "results/dlr_p2/depth_distribution.json").write_text(
        json.dumps(distribution, indent=2), encoding="utf-8"
    )
    return lines, distribution


def _share(mask: np.ndarray, n_valid: int) -> float:
    if n_valid == 0:
        return 0.0
    return float(mask.sum() * 100.0 / n_valid)


def _pct_stats(values: np.ndarray) -> dict:
    if len(values) == 0:
        return {}
    qs = np.percentile(values, [1, 5, 25, 50, 75, 95, 99])
    return {
        "min": float(np.min(values)),
        "p01": float(qs[0]),
        "p05": float(qs[1]),
        "p25": float(qs[2]),
        "median": float(qs[3]),
        "p75": float(qs[4]),
        "p95": float(qs[5]),
        "p99": float(qs[6]),
        "max": float(np.max(values)),
    }


def _longest_false(valid: np.ndarray, covered: np.ndarray) -> int:
    best = cur = 0
    for is_valid, is_covered in zip(valid, covered):
        if not is_valid:
            cur = 0
            continue
        if not is_covered:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return best


def choose_windows(rows: list[dict]) -> list[dict]:
    mids = np.array([np.nan if row["mid_price"] is None else row["mid_price"] for row in rows], dtype=float)
    vols = []
    for start in range(0, 86_400, 900):
        segment = mids[start : start + 900]
        good = np.isfinite(segment)
        if good.sum() < 600:
            continue
        returns = np.diff(np.log(segment[good]))
        if len(returns) < 600:
            continue
        vols.append((start, float(np.std(returns))))
    if not vols:
        return []
    values = np.array([item[1] for item in vols])
    median = float(np.median(values))
    high = max(vols, key=lambda item: (item[1], -item[0]))
    low = min(vols, key=lambda item: (item[1], item[0]))
    normal = min(vols, key=lambda item: (abs(item[1] - median), item[0]))
    picked = []
    for kind, (start, vol) in (("hohe realisierte Volatilität", high), ("normale Marktaktivität", normal), ("geringe realisierte Volatilität", low)):
        hh, mm = divmod(start // 60, 60)
        title = f"{kind}, {hh:02d}:{mm:02d} UTC, std(log mid)={vol:.6g}"
        sl = rows[start : start + 900]
        picked.append(
            {
                "title": title,
                "start_second": start,
                "vol": vol,
                "kind": kind,
                "minute_frac": [i / 60 for i in range(900)],
                "mid": [row["mid_price"] for row in sl],
                "up": [np.nan if row["resistance_up_100"] is None else row["resistance_up_100"] for row in sl],
                "down": [np.nan if row["resistance_down_100"] is None else row["resistance_down_100"] for row in sl],
                "buy": [row["aggressive_buy_notional"] for row in sl],
                "sell": [row["aggressive_sell_notional"] for row in sl],
            }
        )
    return picked


def write_charts(rows, coverage, windows) -> None:
    chart_dir = ROOT / "charts/dlr_p2"
    chart_dir.mkdir(parents=True, exist_ok=True)
    save_chart_a(
        chart_dir / "chart_a_full_day.png",
        [row["timestamp_ms"] for row in rows],
        [np.nan if row["mid_price"] is None else row["mid_price"] for row in rows],
        [np.nan if row["resistance_up_100"] is None else row["resistance_up_100"] for row in rows],
        [np.nan if row["resistance_down_100"] is None else row["resistance_down_100"] for row in rows],
        [np.nan if row["liquidity_ratio_100"] is None else row["liquidity_ratio_100"] for row in rows],
        [row["aggressive_buy_notional"] for row in rows],
        [row["aggressive_sell_notional"] for row in rows],
        DAY0_MS,
    )
    labels = ["00:00 UTC", "06:00 UTC", "12:00 UTC", "18:00 UTC"]
    indexes = [0, 6 * 3600, 12 * 3600, 18 * 3600]
    payload = {}
    for label, idx in zip(labels, indexes):
        row = rows[idx]
        if not row["book_valid"]:
            payload[label] = None
            continue
        payload[label] = {
            "book_valid": True,
            "ask_keys": [f"resistance_up_{key}" for key in KEYS],
            "bid_keys": [f"resistance_down_{key}" for key in KEYS],
            **{f"resistance_up_{key}": row[f"resistance_up_{key}"] for key in KEYS},
            **{f"resistance_down_{key}": row[f"resistance_down_{key}"] for key in KEYS},
        }
    save_chart_b(chart_dir / "chart_b_resistance_curves.png", payload, DIST_PCT)
    if windows:
        save_chart_c(chart_dir / "chart_c_detail_windows.png", windows)
    save_chart_d(
        chart_dir / "chart_d_coverage.png",
        DIST_PCT,
        [row["bid_coverage_pct"] for row in coverage],
        [row["ask_coverage_pct"] for row in coverage],
        [row["both_sides_coverage_pct"] for row in coverage],
    )


def _series_stats(rows: list[dict], name: str) -> dict:
    values = np.array([np.nan if row[name] is None else row[name] for row in rows], dtype=float)
    values = values[np.isfinite(values)]
    if len(values) == 0:
        return {"n": 0}
    return {
        "n": int(len(values)),
        "min": float(np.min(values)),
        "p25": float(np.percentile(values, 25)),
        "median": float(np.median(values)),
        "p75": float(np.percentile(values, 75)),
        "max": float(np.max(values)),
    }


def write_reports(rows, meta, trades, coverage, distribution, windows, elapsed, peak_kb) -> None:
    stats = asdict(meta["stats"])
    snap = meta["first_snapshot_resistance"]
    p1 = {
        "ask_100": 5375060.5,
        "bid_100": 5863864.65,
        "ask_200": 5986528.72,
        "bid_200": 6457292.22,
    }
    exact = None
    if snap is not None:
        exact = {
            "ask_100": snap["ask_100"]["a"],
            "bid_100": snap["bid_100"]["a"],
            "ask_200": snap["ask_200"]["a"],
            "bid_200": snap["bid_200"]["a"],
            "mid": snap["mid_twice"] / 2 / 100000,
            "levels_bid": snap["bid_levels"],
            "levels_ask": snap["ask_levels"],
        }
    compare = {}
    if exact is not None:
        for key, published in p1.items():
            compare[key] = {
                "p1_rounded": published,
                "p2_exact": exact[key],
                "abs_diff": abs(exact[key] - published),
            }
    status_counts = {}
    valid_n = 0
    for row in rows:
        status_counts[row["data_quality_status"]] = status_counts.get(row["data_quality_status"], 0) + 1
        if row["book_valid"]:
            valid_n += 1
    both_100 = next(item for item in coverage if item["distance_pct"] == 1.0)
    both_200 = next(item for item in coverage if item["distance_pct"] == 2.0)
    if stats["sequence_gaps"] > 0 and valid_n < 80_000:
        status = "DLR_P2_ORDERBOOK_RECONSTRUCTION_FAILED"
    elif trades["rows"] == 0 or trades["trade_seconds_on_invalid_book"] == trades["seconds_with_trades"]:
        status = "DLR_P2_TRADE_SYNC_FAILED"
    elif both_100["both_sides_coverage_pct"] < 50:
        status = "DLR_P2_DATA_COVERAGE_INSUFFICIENT"
    else:
        status = "DLR_P2_PILOT_PASS_WITH_LIMITATIONS"
    zip_bytes = (ROOT / "data/raw/dlr_p2/2026-11-27_DOGEUSDT_ob200.data.zip").stat().st_size
    parquet = ROOT / "results/dlr_p2/liquidity_resistance_1s.parquet"
    artifacts = _artifact_bytes()
    resistance = {
        key: {
            "up": _series_stats(rows, f"resistance_up_{key}"),
            "down": _series_stats(rows, f"resistance_down_{key}"),
        }
        for key in KEYS
    }
    segments = _segments(rows)
    audit = {
        "symbol": "DOGEUSDT",
        "day_utc": "2026-11-27",
        "archive_bytes": zip_bytes,
        "events_seen": meta["events_seen"],
        "book_rules": {
            "snapshot_resets": True,
            "qty_0_deletes": True,
            "u_rule": "CONSERVATIVE_U_PLUS_ONE",
            "u_rule_in_official_level_200_text": False,
            "seq_is_gap_detector": False,
            "seq_meaning": "Cross sequence. Smaller seq is earlier across depth topics. Not required to be +1.",
            "event_clock": "cts",
        },
        "stats": stats,
        "rows": len(rows),
        "valid_rows": valid_n,
        "status_counts": status_counts,
        "first_snapshot_vs_p1": compare,
        "first_snapshot_exact": exact,
        "p1_difference_reason": "P1 stored the same sum rounded to cents. P2 keeps the exact price*qty sum. Tick-floor and raw price<=target matched on this snapshot because every level is on the 0.00001 grid.",
    }
    (ROOT / "results/dlr_p2/orderbook_reconstruction_audit.json").write_text(
        json.dumps(audit, indent=2), encoding="utf-8"
    )
    (ROOT / "results/dlr_p2/public_trade_join_audit.json").write_text(
        json.dumps(trades, indent=2), encoding="utf-8"
    )
    resource_doc = {
        "elapsed_sec": elapsed,
        "peak_rss_kb": peak_kb,
        "peak_rss_gib": peak_kb / 1024 / 1024,
        "rss_limit_gib": 1.5,
        "archive_bytes": zip_bytes,
        "parquet_bytes": parquet.stat().st_size,
        "research_artifact_bytes": artifacts,
        "artifact_limit_bytes": 2 * 1024**3,
        "download_bytes": zip_bytes,
        "download_limit_bytes": 250 * 1024**2,
        "estimates": {
            "label": "ESTIMATE",
            "basis": "This single day, streamed once. Not a census of other days.",
            "sequential_30_days_zip_bytes": zip_bytes * 30,
            "sequential_331_days_zip_bytes": zip_bytes * 331,
            "sequential_30_days_elapsed_sec": elapsed * 30,
            "sequential_331_days_elapsed_sec": elapsed * 331,
            "ram_if_one_day_at_a_time_gib": peak_kb / 1024 / 1024,
            "parquet_30_days_bytes": parquet.stat().st_size * 30,
            "parquet_331_days_bytes": parquet.stat().st_size * 331,
            "note": "Other 2026 orderbook days in the P1 HEAD sample ranged from about 28 MB to 66 MB. Scaling this 55 MB day is not the P1 mean.",
        },
    }
    (ROOT / "results/dlr_p2/resource_usage.json").write_text(
        json.dumps(resource_doc, indent=2), encoding="utf-8"
    )
    summary = {
        "status": status,
        "day_utc": "2026-11-27",
        "valid_seconds": valid_n,
        "coverage": coverage,
        "resistance_usdt": resistance,
        "segments_usdt_median": segments,
        "windows": [
            {"kind": item["kind"], "start_second": item["start_second"], "vol": item["vol"], "title": item["title"]}
            for item in windows
        ],
        "elapsed_sec": elapsed,
        "peak_rss_kb": peak_kb,
        "sequence_gaps": stats["sequence_gaps"],
        "trade_rows": trades["rows"],
        "invalid_seconds_utc": [
            datetime.fromtimestamp(row["timestamp_ms"] / 1000, timezone.utc).isoformat()
            for row in rows
            if not row["book_valid"]
        ],
        "level_counts": {
            "bid_min": min(row["bid_levels"] for row in rows if row["book_valid"]),
            "bid_max": max(row["bid_levels"] for row in rows if row["book_valid"]),
            "ask_min": min(row["ask_levels"] for row in rows if row["book_valid"]),
            "ask_max": max(row["ask_levels"] for row in rows if row["book_valid"]),
        },
        "mid_price": {
            "min": min(row["mid_price"] for row in rows if row["mid_price"] is not None),
            "max": max(row["mid_price"] for row in rows if row["mid_price"] is not None),
        },
        "ts_cts_mean_ms": (stats["ts_cts_abs_sum_ms"] / stats["ts_cts_n"]) if stats["ts_cts_n"] else None,
        "both_sides_1pct": both_100["both_sides_coverage_pct"],
        "both_sides_2pct": both_200["both_sides_coverage_pct"],
        "span": {"bid": distribution["bid_span_pct"], "ask": distribution["ask_span_pct"]},
    }
    (ROOT / "results/dlr_p2/dlr_p2_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps({"status": status, "elapsed_sec": round(elapsed, 1), "peak_rss_kb": peak_kb, "valid": valid_n}, indent=2))


def _segments(rows: list[dict]) -> dict:
    edges = ["000", *KEYS]
    out = {}
    for prev, cur in zip(edges, KEYS):
        ask_vals = []
        bid_vals = []
        for row in rows:
            if not row[f"cover_ask_{cur}"] or not row[f"cover_bid_{cur}"]:
                continue
            ask_cur = row[f"resistance_up_{cur}"]
            bid_cur = row[f"resistance_down_{cur}"]
            if prev == "000":
                ask_vals.append(ask_cur)
                bid_vals.append(bid_cur)
            else:
                if row[f"resistance_up_{prev}"] is None or row[f"resistance_down_{prev}"] is None:
                    continue
                ask_vals.append(ask_cur - row[f"resistance_up_{prev}"])
                bid_vals.append(bid_cur - row[f"resistance_down_{prev}"])
        out[cur] = {
            "ask_median": float(np.median(ask_vals)) if ask_vals else None,
            "bid_median": float(np.median(bid_vals)) if bid_vals else None,
            "n": len(ask_vals),
        }
    return out


def _artifact_bytes() -> int:
    total = 0
    for folder in (ROOT / "data/raw/dlr_p2", ROOT / "data/processed/dlr_p2", ROOT / "results/dlr_p2", ROOT / "charts/dlr_p2"):
        if not folder.exists():
            continue
        for path in folder.rglob("*"):
            if path.is_file():
                total += path.stat().st_size
    return total


if __name__ == "__main__":
    main()
