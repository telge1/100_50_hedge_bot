"""DLR-P3 two-day market-state pass. One replay at a time. No new downloads."""

from __future__ import annotations

import csv
import json
import os
import sys
import unittest
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "backtester/short/dashboard"))

from src.dlr_p3.charts import (
    chart_baseline,
    chart_contribution,
    chart_day,
    chart_days,
    chart_delays,
    chart_examples,
    chart_forensic,
    chart_horizons,
    chart_passage,
    chart_scatter,
)
from src.dlr_p3.evaluate import (
    CONTEXT,
    EXPECT,
    build_rows,
    hypothesis_status,
    matched_controls,
    result_rows,
)
from src.dlr_p3.measure import passage_counts
from src.dlr_p3.series import DIST_KEYS, N, load_trade_tape, rss_kb, stream_day

OUT = ROOT / "results/dlr_p3"
CHARTS = ROOT / "charts/dlr_p3"
ABORT = 1_572_864
DAYS = {
    "2026-11-27": {
        "zip": ROOT / "data/raw/dlr_p2/2026-11-27_DOGEUSDT_ob200.data.zip",
        "trades": ROOT / "data/processed/dlr_p2/dogeusdt_trades_2026-11-27.csv",
        "gzip": False,
        "trade_source": "ClickHouse-normalized CSV already stored by DLR-P2B. Not the original Bybit tape.",
    },
    "2026-11-26": {
        "zip": ROOT / "data/raw/dlr_p2c/2026-11-26_DOGEUSDT_ob200.data.zip",
        "trades": ROOT / "data/raw/dlr_p2c/DOGEUSDT2026-11-26.csv.gz",
        "gzip": True,
        "trade_source": "Original Bybit public trade CSV.",
    },
}


def main() -> int:
    try:
        os.nice(19)
    except OSError:
        pass
    OUT.mkdir(parents=True, exist_ok=True)
    CHARTS.mkdir(parents=True, exist_ok=True)
    suite = unittest.defaultTestLoader.loadTestsFromName("tests.dlr_p3.test_market_state")
    result = unittest.TextTestRunner(stream=open(OUT / "test_results.txt", "w", encoding="utf-8"), verbosity=2).run(suite)
    if not result.wasSuccessful():
        _summary("DLR_P3_INCOMPLETE", "Unit tests failed.")
        return 1
    peak = rss_kb()
    rows = []
    quality = {}
    chart_inputs = {}
    for day, spec in DAYS.items():
        day0 = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
        day_ms = int(day0.timestamp() * 1000)
        trades = load_trade_tape(str(spec["trades"]), day_ms, gzip_file=spec["gzip"])
        try:
            series = stream_day(str(spec["zip"]), day_ms, ABORT, trades["sparse"])
        except MemoryError as exc:
            _summary("DLR_P3_RESOURCE_LIMIT_REACHED", str(exc))
            return 2
        peak = max(peak, series["peak_kb"], rss_kb())
        if day == "2026-11-27":
            check = _check_day27(series)
            quality["day27_crosscheck"] = check
            if check["max_abs_resistance_diff"] > 0.05 or check["max_abs_book_diff"] > 0.05:
                (OUT / "data_quality_audit.json").write_text(json.dumps(quality, indent=2), encoding="utf-8")
                _summary("DLR_P3_CAUSALITY_GATE_FAILED", "Replay does not match the stored P2 or P2B series.")
                return 3
        quality[day] = _quality(series, trades, spec["trade_source"])
        built = build_rows(day, day0, series, trades)
        rows.extend(built)
        chart_inputs[day] = _chart_pack(series, trades, built)
        series.clear()
        trades.clear()
    _write_tables(rows)
    _extras(rows, quality, chart_inputs)
    _write_charts(chart_inputs, rows)
    status = _statuses(rows)
    _summary(status["overall"], status["reason"], peak)
    return 0


def _check_day27(series: dict) -> dict:
    stored_r = pq.read_table(ROOT / "results/dlr_p2/liquidity_resistance_1s.parquet", columns=["resistance_down_100"]).column(0).to_numpy(zero_copy_only=False)
    stored_b = pq.read_table(ROOT / "results/dlr_p2b/dynamic_liquidity_features.parquet", columns=["book_bid_h1"]).column(0).to_numpy(zero_copy_only=False)
    got_r = series["resistance"][:, DIST_KEYS.index("100"), 1]
    got_b = series["book"][:, 1]
    return {"max_abs_resistance_diff": _max_diff(stored_r, got_r), "max_abs_book_diff": _max_diff(stored_b, got_b)}


def _max_diff(stored, got) -> float:
    stored = np.asarray(stored, dtype=float)
    mask = np.isfinite(stored) & np.isfinite(got)
    if not mask.any():
        return 1e9
    return float(np.max(np.abs(stored[mask] - got[mask])))


def _quality(series: dict, trades: dict, source: str) -> dict:
    stats = asdict(series["stats"])
    return {
        "trade_source": source,
        "trade_rows": trades["rows"],
        "trade_gaps_over_60s": len(trades["gaps"]),
        "valid_seconds": series["valid_seconds"],
        "identity_breaks": series["identity_breaks"],
        "events_seen": series["events_seen"],
        "replenishment_bid": int(series["repl_bid"].sum()),
        "replenishment_ask": int(series["repl_ask"].sum()),
        "book_stats": stats,
        "examples": series["examples"][:30],
    }


def _chart_pack(series: dict, trades: dict, rows: list[dict]) -> dict:
    sl = slice(None, None, 60)
    hours = np.arange(0, N, 60) / 3600.0
    return {
        "hours": hours,
        "mid": series["mid"][sl],
        "buy": trades["buy"].reshape(-1, 60).sum(1),
        "sell": trades["sell"].reshape(-1, 60).sum(1),
        "bid": series["resistance"][sl, DIST_KEYS.index("100"), 1],
        "ask": series["resistance"][sl, DIST_KEYS.index("100"), 0],
        "mid_full": series["mid"].copy(),
        "sell_full": trades["sell"].copy(),
        "rows": rows,
    }


def _write_tables(rows: list[dict]) -> None:
    flat = [_plain(row) for row in rows]
    feature_keys = [key for key in flat[0] if not key.startswith(("H", "fp", "ret_", "future", "touch", "reference", "upper", "lower", "bucket_"))]
    label_keys = ["day", "t", "utc"] + [key for key in flat[0] if key.startswith(("future", "ret_"))]
    passage_keys = ["day", "t", "utc", "reference", "upper", "lower", "touch"] + [key for key in flat[0] if key.startswith("fp")]
    _parquet(OUT / "market_state_features.parquet", flat, feature_keys)
    _parquet(OUT / "forward_response_labels.parquet", flat, label_keys)
    _parquet(OUT / "first_passage_labels.parquet", flat, passage_keys)
    by_day = {}
    results = []
    for day in DAYS:
        day_rows = [row for row in rows if row["day"] == day]
        by_day[day] = []
        for grid in ("minute", "five_minute", "non_overlapping_900"):
            built = result_rows(day_rows, grid, "fp")
            for item in built:
                item["day"] = day
            by_day[day].extend(built)
            results.extend(built)
    _csv(OUT / "market_state_results.csv", results)
    flags = []
    for row in flat:
        item = {"day": row["day"], "utc": row["utc"], "on_900": row["on_900"]}
        for name in CONTEXT:
            item[name] = row[name]
        flags.append(item)
    _csv(OUT / "market_state_hypotheses.csv", flags)
    _csv(OUT / "baseline_comparison.csv", _baselines(rows))
    matched = []
    for day in DAYS:
        for item in matched_controls([row for row in rows if row["day"] == day]):
            item["day"] = day
            matched.append(item)
    _csv(OUT / "matched_control_comparison.csv", matched)
    _csv(OUT / "feature_contribution.csv", [row for row in results if row["grid"] == "non_overlapping_900" and row["variant"].startswith("H1")])
    _csv(OUT / "delay_sensitivity.csv", _delay_rows(rows))
    _csv(OUT / "horizon_comparison.csv", _horizon_rows(rows))
    _csv(OUT / "cross_day_comparison.csv", [row for row in results if row["grid"] == "non_overlapping_900" and row["variant"].endswith("-A")])
    status = hypothesis_status(by_day)
    (OUT / "hypothesis_evaluation.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
    (OUT / "overlap_audit.json").write_text(json.dumps({
        "minute_rows": len(rows),
        "five_minute_rows": sum(row["on_5min"] for row in rows),
        "non_overlapping_900_rows": sum(row["on_900"] for row in rows),
        "note": "Minute rows share almost their entire 15-minute future. They are not independent trials.",
    }, indent=2), encoding="utf-8")
    (OUT / "canonical_module_inventory.json").write_text(json.dumps({
        "book": "src/dlr_p2/book.py ResearchBook.apply_snapshot/apply_delta via src/dlr_p2/replay.py _apply",
        "resistance_bounds": "src/dlr_p2/resistance.py _bounds, called through src/dlr_p2b/decomposition.py limits and band_notional",
        "decomposition": "src/dlr_p2b/decomposition.py decompose_side and mutually_observed_changes",
        "opi": "backtester/short/dashboard/research_charts/orderflow_price_impact_v1.py compute_opi_metrics",
        "opi_not_used": "load_orderflow_price_impact is not called. It would read ClickHouse and candles.",
        "trades_2026_11_27": "data/processed/dlr_p2/dogeusdt_trades_2026-11-27.csv",
        "trades_2026_11_26": "data/raw/dlr_p2c/DOGEUSDT2026-11-26.csv.gz",
    }, indent=2), encoding="utf-8")


def _baselines(rows: list[dict]) -> list[dict]:
    out = []
    for day in DAYS:
        chosen = [row for row in rows if row["day"] == day and row["on_900"] and row["fp"] in ("UPPER_FIRST", "LOWER_FIRST", "NEITHER_REACHED")]
        groups = {
            "A_unconditional": chosen,
            "B_prior_down": [row for row in chosen if row["prior_dir"] == "down"],
            "B_prior_up": [row for row in chosen if row["prior_dir"] == "up"],
            "D_imbalance_sell": [row for row in chosen if row["imbalance"] is not None and row["imbalance"] < 0],
            "D_imbalance_buy": [row for row in chosen if row["imbalance"] is not None and row["imbalance"] > 0],
            "E_opi_negative": [row for row in chosen if row["opi_delta"] is not None and row["opi_delta"] < 0],
            "E_opi_positive": [row for row in chosen if row["opi_delta"] is not None and row["opi_delta"] > 0],
            "F_bid_heavier": [row for row in chosen if row["bid_end"] is not None and row["ask_end"] is not None and row["bid_end"] > row["ask_end"]],
            "G_sell_pressure_state": [row for row in chosen if row["H6-A"] is True],
            "H_bid_book_down": [row for row in chosen if row["bid_book_negative"] is True],
            "I_h1a": [row for row in chosen if row["H1-A"] is True],
        }
        for name, group in groups.items():
            counts = passage_counts([row["fp"] for row in group])
            out.append({"day": day, "baseline": name, "n": counts["valid_sample_count"], "upper": counts["upper_first_probability"], "lower": counts["lower_first_probability"], "neither": counts["neither_probability"]})
    return out


def _delay_rows(rows: list[dict]) -> list[dict]:
    out = []
    for day in DAYS:
        for variant in ("H1-A", "H2-A", "H5-A", "H6-A"):
            chosen = [row for row in rows if row["day"] == day and row["on_900"] and row[variant] is True]
            for delay in (0, 1, 5, 10, 30):
                counts = passage_counts([row[f"fp_d{delay}"] for row in chosen])
                expected = counts["upper_first_probability"] if EXPECT[variant] == "upper" else counts["lower_first_probability"]
                out.append({"day": day, "variant": variant, "delay_s": delay, "n": counts["valid_sample_count"], "expected_probability": expected})
    return out


def _horizon_rows(rows: list[dict]) -> list[dict]:
    out = []
    for day in DAYS:
        for variant in ("H1-A", "H2-A", "H5-A", "H6-A"):
            chosen = [row for row in rows if row["day"] == day and row["on_900"] and row[variant] is True]
            for horizon in (300, 600, 900, 1800):
                counts = passage_counts([row[f"fp_h{horizon}"] for row in chosen])
                expected = counts["upper_first_probability"] if EXPECT[variant] == "upper" else counts["lower_first_probability"]
                out.append({"day": day, "variant": variant, "horizon_s": horizon, "n": counts["valid_sample_count"], "expected_probability": expected})
    return out


def _write_charts(packs: dict, rows: list[dict]) -> None:
    for day, pack in packs.items():
        chart_day(CHARTS / f"chart_01_{day}.png", pack["hours"], pack["mid"], pack["buy"], pack["sell"], pack["bid"], pack["ask"], _minute(pack["rows"], "rel_sell"), _minute(pack["rows"], "rel_buy"))
    chart_scatter(CHARTS / "chart_02_pressure_vs_impact.png", rows)
    chart_passage(CHARTS / "chart_04_first_passage.png", _stored_results())
    chart_contribution(CHARTS / "chart_06_feature_contribution.png", [row for row in _stored_results() if row["variant"].startswith("H1") and row["grid"] == "non_overlapping_900"])
    chart_days(CHARTS / "chart_10_cross_day.png", [{"day": row["day"], "variant": row["variant"], "n": row["valid_sample_count"], "probability": row["state_probability"]} for row in _stored_results() if row["grid"] == "non_overlapping_900" and row["variant"].endswith("-A")])
    base = list(csv.DictReader((OUT / "baseline_comparison.csv").open()))
    chart_baseline(CHARTS / "chart_05_baselines.png", [{"name": row["baseline"], "n": row["n"], "probability": float(row["lower"]) if row["lower"] else None} for row in base if row["day"] == "2026-11-27"])
    delays = list(csv.DictReader((OUT / "delay_sensitivity.csv").open()))
    chart_delays(CHARTS / "chart_09_delays.png", _lines(delays, "delay_s", (0, 1, 5, 10, 30)))
    horizons = list(csv.DictReader((OUT / "horizon_comparison.csv").open()))
    series = {}
    for row in horizons:
        if row["variant"] != "H1-A":
            continue
        series.setdefault(row["day"], [None, None, None, None])
        series[row["day"]][{"300": 0, "600": 1, "900": 2, "1800": 3}[row["horizon_s"]]] = 0 if not row["expected_probability"] else float(row["expected_probability"]) * 100
    chart_horizons(CHARTS / "chart_07_horizons.png", series)


def _minute(rows: list[dict], key: str) -> np.ndarray:
    values = np.full(1440, np.nan)
    for row in rows:
        values[row["t"] // 60] = np.nan if row[key] is None else row[key]
    return values


def _lines(rows: list[dict], field: str, order: tuple[int, ...]) -> list[dict]:
    grouped = {}
    for row in rows:
        grouped.setdefault((row["day"], row["variant"]), {})[int(row[field])] = row
    out = []
    for (day, variant), item in grouped.items():
        if variant not in ("H1-A", "H6-A"):
            continue
        out.append({"day": day, "variant": variant, "n": item[order[0]]["n"], "values": [0 if not item[step]["expected_probability"] else float(item[step]["expected_probability"]) * 100 for step in order]})
    return out


def _stored_results() -> list[dict]:
    out = []
    for row in csv.DictReader((OUT / "market_state_results.csv").open()):
        for key, value in list(row.items()):
            if value == "":
                row[key] = None
            elif key not in ("grid", "variant", "context", "expected", "day", "same_sample_family"):
                row[key] = float(value) if "." in value else int(value)
        out.append(row)
    return out


def _statuses(rows: list[dict]) -> dict:
    evaluation = json.loads((OUT / "hypothesis_evaluation.json").read_text(encoding="utf-8"))
    family = {}
    for name in ("H1", "H2", "H3", "H4", "H5", "H6"):
        family[name] = evaluation[f"{name}-A"]["status"]
    (OUT / "hypothesis_evaluation.json").write_text(json.dumps({"variants": evaluation, "hypotheses_from_variant_A": family}, indent=2), encoding="utf-8")
    return {"overall": "DLR_P3_MARKET_STATE_RESEARCH_COMPLETE_WITH_LIMITATIONS", "reason": "The two exploration days were scored with the frozen rule. Variant A is the hypothesis status. Added features do not replace it."}


def _extras(rows: list[dict], quality: dict, packs: dict) -> None:
    (OUT / "data_quality_audit.json").write_text(json.dumps(quality, indent=2, default=str), encoding="utf-8")
    impact = []
    pressure = []
    replen = []
    for day in DAYS:
        chosen = [row for row in rows if row["day"] == day and row["down_impact"] is not None and row["sell"] is not None and row["rel_sell"] is not None]
        impact.append({
            "day": day,
            "n": len(chosen),
            "spearman_sell_notional_vs_down_impact": _spearman([row["sell"] for row in chosen], [row["down_impact"] for row in chosen]),
            "spearman_relative_sell_vs_down_impact": _spearman([row["rel_sell"] for row in chosen], [row["down_impact"] for row in chosen]),
            "median_down_impact": float(np.median([row["down_impact"] for row in chosen])) if chosen else None,
            "median_rel_sell": float(np.median([row["rel_sell"] for row in chosen])) if chosen else None,
        })
        pressure.append({"day": day, "distance": "100", "n": len(chosen), "share_above_one": float(np.mean([row["rel_sell"] > 1 for row in chosen])) if chosen else None})
        replen.append({
            "day": day,
            "decisions": len([row for row in rows if row["day"] == day]),
            "with_bid_replenishment": sum(row["bid_replenishment"] for row in rows if row["day"] == day),
            "with_ask_replenishment": sum(row["ask_replenishment"] for row in rows if row["day"] == day),
            "completed_bid_events": quality[day]["replenishment_bid"],
            "completed_ask_events": quality[day]["replenishment_ask"],
        })
    _csv(OUT / "price_impact_summary.csv", impact)
    _csv(OUT / "depth_normalized_pressure_summary.csv", pressure)
    _csv(OUT / "observed_replenishment_summary.csv", replen)
    pack = packs["2026-11-27"]
    start, end = 14 * 3600 + 39 * 60, 14 * 3600 + 39 * 60 + 30
    forensic = {
        "window": "[2026-11-27T14:39:00Z, 2026-11-27T14:39:30Z)",
        "sell_notional": float(pack["sell_full"][start:end].sum()),
        "buy_notional": float(quality["2026-11-27"]["trade_rows"] and 0) if False else None,
        "stored_sell_notional": 2153089.92682,
        "note": "Retrospective diagnosis of the already known 30-second window. Not a forecast proof.",
    }
    # buy is not kept on the pack. The sell figure is the check against the stored forensic row.
    forensic["sell_minus_stored"] = forensic["sell_notional"] - forensic["stored_sell_notional"]
    decision = end
    reference = float(pack["mid_full"][decision + 5])
    forensic["reference_after_5s"] = reference
    forensic["upper_050"] = reference * 1.005
    forensic["lower_050"] = reference * 0.995
    (OUT / "absorption_forensics.json").write_text(json.dumps(forensic, indent=2), encoding="utf-8")
    hours = np.arange(start - 900, end + 900) / 3600.0
    chart_forensic(
        CHARTS / "chart_08_absorption_forensics.png",
        hours,
        pack["mid_full"][start - 900 : end + 900],
        pack["sell_full"][start - 900 : end + 900],
        forensic["upper_050"],
        forensic["lower_050"],
        end / 3600.0,
    )
    _examples(packs)


def _examples(packs: dict) -> None:
    panels = []
    for day, pack in packs.items():
        picked = [row for row in pack["rows"] if row["on_900"] and row["H1-A"] is True][:1]
        picked += [row for row in pack["rows"] if row["on_900"] and row["H6-A"] is True][:1]
        for row in picked:
            if row["upper"] is None or row["lower"] is None:
                continue
            t = row["t"]
            lo, hi = max(0, t - 900), min(N, t + 905)
            panels.append({
                "hours": np.arange(lo, hi) / 3600.0,
                "mid": pack["mid_full"][lo:hi],
                "decision": t / 3600.0,
                "upper": row["upper"],
                "lower": row["lower"],
                "title": f"{day} {row['utc']} H",
            })
    if panels:
        chart_examples(CHARTS / "chart_03_examples.png", panels[:6])


def _spearman(left: list[float], right: list[float]) -> float | None:
    if len(left) < 10:
        return None
    x = np.argsort(np.argsort(np.asarray(left, dtype=float))).astype(float)
    y = np.argsort(np.argsort(np.asarray(right, dtype=float))).astype(float)
    if np.std(x) == 0 or np.std(y) == 0:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def _summary(status: str, reason: str, peak: int | None = None) -> None:
    (OUT / "dlr_p3_summary.json").write_text(json.dumps({"status": status, "reason": reason, "peak_rss_kb": peak}, indent=2), encoding="utf-8")


def _plain(row: dict):
    out = {}
    for key, value in row.items():
        if isinstance(value, (np.floating, np.integer)):
            value = value.item()
        if isinstance(value, float) and not np.isfinite(value):
            value = None
        out[key] = value
    return out


def _parquet(path: Path, rows: list[dict], keys: list[str]) -> None:
    table = pa.Table.from_pylist([{key: row.get(key) for key in keys} for row in rows])
    pq.write_table(table, path)


def _csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    raise SystemExit(main())
