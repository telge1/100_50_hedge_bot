"""DLR-P3A fingerprint pass. One replay at a time. P3 results stay untouched."""

from __future__ import annotations

import csv
import json
import os
import sys
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "backtester/short/dashboard"))

from src.dlr_p2.conventions import DISTANCES
from src.dlr_p3.series import load_trade_tape
from src.dlr_p3a.analyze import PASSAGES, WINDOWS, coverage_rows, decisions, frame, on_grid
from src.dlr_p3a.charts import (
    chart_continuation,
    chart_days,
    chart_distribution,
    chart_effects,
    chart_examples,
    chart_families,
    chart_matched,
    chart_paths,
    chart_replenishment,
    chart_resolution,
    chart_windows,
)
from src.dlr_p3a.discover import effect_rows, family_of, match_pairs, percentiles, select_candidates
from src.dlr_p3a.pass_day import rss_kb, stream
from src.dlr_p3a.report import write_reports

OUT = ROOT / "results/dlr_p3a"
CHARTS = ROOT / "charts/dlr_p3a"
ABORT = 1_572_864
DIST_KEYS = tuple(key for key, _dist in DISTANCES)
CRASH = (14 * 3600 + 15 * 60, 15 * 3600 + 15 * 60)
DAYS = {
    "2026-11-27": {
        "zip": ROOT / "data/raw/dlr_p2/2026-11-27_DOGEUSDT_ob200.data.zip",
        "trades": ROOT / "data/processed/dlr_p2/dogeusdt_trades_2026-11-27.csv",
        "gzip": False,
        "trade_source": "ClickHouse-normalized public trades already stored as CSV. No new query.",
    },
    "2026-11-26": {
        "zip": ROOT / "data/raw/dlr_p2c/2026-11-26_DOGEUSDT_ob200.data.zip",
        "trades": ROOT / "data/raw/dlr_p2c/DOGEUSDT2026-11-26.csv.gz",
        "gzip": True,
        "trade_source": "Original Bybit historical trade CSV.",
    },
}


def main() -> int:
    os.nice(19)
    OUT.mkdir(parents=True, exist_ok=True)
    CHARTS.mkdir(parents=True, exist_ok=True)
    p3_stamp = (ROOT / "reports/DLR_P3_FINAL_REPORT.md").stat().st_mtime
    suite = unittest.defaultTestLoader.loadTestsFromName("tests.dlr_p3a.test_fingerprints")
    result = unittest.TextTestRunner(stream=open(OUT / "test_results.txt", "w", encoding="utf-8"), verbosity=2).run(suite)
    if not result.wasSuccessful():
        _finish("DLR_P3A_INCOMPLETE", "Unit tests failed.", 0)
        return 1
    peak = rss_kb()
    stored = {}
    quality = {}
    examples = []
    event_example = {}
    for day, spec in DAYS.items():
        day0 = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
        day_ms = int(day0.timestamp() * 1000)
        print(f"load {day}", flush=True)
        trades = load_trade_tape(str(spec["trades"]), day_ms, gzip_file=spec["gzip"])
        try:
            series = stream(str(spec["zip"]), day_ms, ABORT)
        except MemoryError as exc:
            _finish("DLR_P3A_RESOURCE_LIMIT_REACHED", str(exc), peak)
            return 2
        peak = max(peak, series["peak_kb"], rss_kb())
        if day == "2026-11-27":
            check = _check_day27(series)
            quality["day27_crosscheck"] = check
            if check["max_abs_resistance_diff"] > 0.05 or check["max_abs_book_diff"] > 0.05:
                (OUT / "data_quality_audit.json").write_text(json.dumps(quality, indent=2), encoding="utf-8")
                _finish("DLR_P3A_CAUSALITY_GATE_FAILED", "Replay does not match the stored P2 or P2B series.", peak)
                return 3
        quality[day] = {
            "trade_source": spec["trade_source"],
            "trade_rows": trades["rows"],
            "trade_gaps": len(trades["gaps"]),
            "valid_seconds": series["valid_seconds"],
            "events_seen": series["events_seen"],
            "identity_breaks": series["identity_breaks"],
            "snapshots_applied": series["stats"].snapshots_applied,
            "deltas_applied": series["stats"].deltas_applied,
            "sequence_gaps": series["stats"].sequence_gaps,
            "crossed_books": series["stats"].crossed_books,
            "peak_kb": series["peak_kb"],
        }
        print(f"frame {day}", flush=True)
        features, labels = frame(series, trades, int(day0.timestamp()))
        _write_table(OUT / f"features_{day}.parquet", features)
        _write_table(OUT / f"labels_{day}.parquet", labels)
        examples.extend(_examples(day, series["mid"], features, labels))
        if not event_example:
            event_example = _event_example(series, labels)
        stored[day] = {"features": features, "labels": labels}
        del series, trades
        print(f"done {day} rss {rss_kb()}", flush=True)
        peak = max(peak, rss_kb())
    summary = _analyze(stored, quality, peak, examples, event_example)
    if (ROOT / "reports/DLR_P3_FINAL_REPORT.md").stat().st_mtime != p3_stamp:
        _finish("DLR_P3A_INCOMPLETE", "A P3 report changed during the run.", peak)
        return 4
    _finish(summary["status"], summary["status_reason"], peak, summary)
    return 0


def _analyze(stored, quality, peak, examples, event_example) -> dict:
    effects = []
    crash_rows = []
    for day, pack in stored.items():
        times = np.asarray(pack["labels"]["t"])
        for grid, step, offset in (("minute", 60, 0), ("five_minute", 300, 0), ("nonoverlap_900", 900, 900)):
            mask = np.asarray([on_grid(int(t), step, offset) for t in times])
            effects.extend(effect_rows(day, pack["features"], pack["labels"], grid, mask))
        if day == "2026-11-27":
            mask = np.asarray([
                on_grid(int(t), 900, 900) and not _crash_overlap(int(t))
                for t in times
            ])
            crash_rows = effect_rows(day, pack["features"], pack["labels"], "nonoverlap_900_ex_crash", mask)
    prior = {}
    for day in stored:
        found = _one(effects, "w300_signed", day, "UP_VERSUS_DOWN", "nonoverlap_900")
        prior[day] = 0.0 if found is None or found["cohens_d"] is None else abs(found["cohens_d"])
    crash_sign = {}
    for name in {row["feature"] for row in effects}:
        found = _one(crash_rows, name, "2026-11-27", "UP_VERSUS_DOWN", "nonoverlap_900_ex_crash")
        if found is None or found["median_diff"] in (None, 0) or found["n_left"] < 8 or found["n_right"] < 8:
            crash_sign[name] = 0
        else:
            crash_sign[name] = 1 if found["median_diff"] > 0 else -1
    volatility = set()
    for name in {row["feature"] for row in effects}:
        flags = []
        for day in stored:
            move = _one(effects, name, day, "MOVE_VERSUS_RANGE", "nonoverlap_900")
            direct = _one(effects, name, day, "UP_VERSUS_DOWN", "nonoverlap_900")
            if move and direct and move["cohens_d"] is not None and direct["cohens_d"] is not None:
                flags.append(abs(move["cohens_d"]) > abs(direct["cohens_d"]) + 0.05)
        if len(flags) == 2 and all(flags):
            volatility.add(name)
    candidates = select_candidates(effects, prior, crash_sign, volatility)
    _write_dicts(OUT / "fingerprint_effect_sizes.csv", effects)
    _write_dicts(OUT / "crash_exclusion_analysis.csv", [row for row in crash_rows if row["comparison"] == "UP_VERSUS_DOWN"])
    dist_rows, group_rows, resolution, overlap = [], [], [], {"days": {}}
    for day, pack in stored.items():
        times = np.asarray(pack["labels"]["t"])
        for grid, step, offset in (("minute", 60, 0), ("five_minute", 300, 0), ("nonoverlap_900", 900, 900)):
            mask = np.asarray([on_grid(int(t), step, offset) for t in times])
            for key in ("ret_900", "max_up_900", "max_down_900", "range_900"):
                dist_rows.append({"day": day, "grid": grid, "measure": key, **percentiles(_num(pack["labels"][key])[mask])})
            for name, _dist in PASSAGES:
                outcome = np.asarray(pack["labels"][f"g1s_{name}"])[mask]
                group_rows.append({
                    "day": day, "grid": grid, "distance": name, "source": "1s",
                    "up": int(np.sum(outcome == "UP_FIRST")),
                    "down": int(np.sum(outcome == "DOWN_FIRST")),
                    "range": int(np.sum(outcome == "RANGE_NO_TARGET")),
                    "ambiguous": int(np.sum(outcome == "AMBIGUOUS")),
                    "incomplete": int(np.sum(outcome == "DATA_INCOMPLETE")),
                    "n": int(mask.sum()),
                })
            resolution.extend(_resolution(day, pack["labels"], grid, mask))
        overlap["days"][day] = {
            "minute": int(len(times)),
            "five_minute": int(sum(on_grid(int(t), 300, 0) for t in times)),
            "nonoverlap_900": int(sum(on_grid(int(t), 900, 900) for t in times)),
            "note": "Minute rows share future windows. They are not independent trials.",
        }
    matched = _matched(stored)
    family_rows = _family_table(effects)
    _write_dicts(OUT / "future_movement_distribution.csv", dist_rows)
    _write_dicts(OUT / "outcome_group_statistics.csv", group_rows)
    _write_dicts(OUT / "first_passage_resolution_comparison.csv", resolution)
    _write_dicts(OUT / "matched_control_comparison.csv", matched)
    _write_dicts(OUT / "feature_family_comparison.csv", family_rows)
    _write_dicts(OUT / "feature_coverage_matrix.csv", coverage_rows(stored["2026-11-27"]["features"]))
    _write_dicts(OUT / "observation_window_comparison.csv", _window_table(effects))
    _write_dicts(OUT / "replenishment_intensity_analysis.csv", _repl_table(stored))
    _write_dicts(OUT / "price_impact_residual_analysis.csv", _residual_table(stored))
    _write_dicts(OUT / "cross_day_robustness.csv", _robust_table(effects))
    _write_dicts(OUT / "fingerprint_feature_distributions.csv", _feature_distributions(stored))
    _write_dicts(OUT / "feature_redundancy_analysis.csv", _redundancy(effects, prior))
    _write_dicts(OUT / "fingerprint_candidates_summary.csv", candidates)
    (OUT / "fingerprint_candidates.json").write_text(json.dumps({
        "rule": "configs/dlr_p3a_research_config.json",
        "candidates": candidates,
        "result": "NO_REASONABLE_FINGERPRINT_CANDIDATE" if not candidates else "CANDIDATES_UNDER_THE_FROZEN_RULE",
    }, indent=2), encoding="utf-8")
    (OUT / "overlap_audit.json").write_text(json.dumps(overlap, indent=2), encoding="utf-8")
    (OUT / "multiple_testing_inventory.json").write_text(json.dumps({
        "effect_rows": len(effects),
        "features": len({row["feature"] for row in effects}),
        "comparisons": sorted({row["comparison"] for row in effects}),
        "grids": sorted({row["grid"] for row in effects}),
        "days": 2,
        "note": "Every computed contrast is retained. No cell was dropped for a weak effect.",
    }, indent=2), encoding="utf-8")
    (OUT / "data_quality_audit.json").write_text(json.dumps(quality, indent=2), encoding="utf-8")
    (OUT / "canonical_module_inventory.json").write_text(json.dumps(_inventory(), indent=2), encoding="utf-8")
    (OUT / "p3_feature_completeness_audit.json").write_text(json.dumps(_p3_audit(), indent=2), encoding="utf-8")
    chart_distribution(stored, CHARTS / "01_future_movement_distribution.png")
    chart_paths(stored, CHARTS / "02_price_movement_fingerprints.png")
    chart_continuation(stored, CHARTS / "03_continuation_versus_reversal.png")
    chart_effects(effects, CHARTS / "04_feature_separation.png")
    chart_families(effects, CHARTS / "05_orderbook_versus_price_volume.png")
    chart_windows(effects, CHARTS / "06_observation_window_comparison.png")
    chart_resolution(resolution, event_example, CHARTS / "07_first_passage_resolution.png")
    chart_replenishment(stored, CHARTS / "08_replenishment_intensity.png")
    chart_matched(matched, CHARTS / "09_matched_control_comparison.png")
    chart_days(effects, CHARTS / "10_cross_day_robustness.png")
    chart_examples(examples, CHARTS / "11_market_examples.png")
    if event_example:
        _write_dicts(OUT / "event_level_first_passage_example.csv", event_example["rows"])
    _samples(stored)
    status = "DLR_P3A_EXPLORATORY_CANDIDATES_FOUND" if candidates else "DLR_P3A_NO_REASONABLE_FINGERPRINT_CANDIDATE"
    reason = "At least one feature passed the frozen rule." if candidates else "No feature passed the frozen rule on both days."
    return {
        "status": status,
        "status_reason": reason,
        "candidates": candidates,
        "prior_abs_d": prior,
        "volatility_features": len(volatility),
        "effect_rows": len(effects),
        "group_rows": group_rows,
        "resolution": resolution,
        "matched": matched,
        "family_rows": family_rows,
        "quality": quality,
        "overlap": overlap,
        "peak_kb": peak,
        "same_sign": _robust_table(effects),
    }


def _examples(day, mid, features, labels) -> list[dict]:
    outcome = labels["g1s_025"]
    direction = features["prior_dir"]
    wanted = {
        "up": lambda i: outcome[i] == "UP_FIRST",
        "down": lambda i: outcome[i] == "DOWN_FIRST",
        "range": lambda i: outcome[i] == "RANGE_NO_TARGET",
        "continuation": lambda i: direction[i] == "up" and outcome[i] == "UP_FIRST",
        "reversal": lambda i: direction[i] == "up" and outcome[i] == "DOWN_FIRST",
    }
    found = []
    used = set()
    times = labels["t"]
    for name, test in wanted.items():
        for i, t in enumerate(times):
            if on_grid(int(t), 900, 900) and test(i) and i not in used:
                found.append(_slice(day, mid, int(t), f"{day} {name}"))
                used.add(i)
                break
    if day == "2026-11-27" and 52740 in times:
        found.append(_slice(day, mid, 52740, "2026-11-27 14:39 failed absorption example"))
    return found[:6]


def _slice(day, mid, t, title) -> dict:
    left = max(0, t - 900)
    right = min(len(mid), t + 5 + 900)
    return {"day": day, "t": t - left, "title": title, "mid": mid[left:right].tolist()}


def _event_example(series, labels) -> dict:
    mid = series["mid"]
    for i, t in enumerate(labels["t"]):
        if labels["g1s_025"][i] == "RANGE_NO_TARGET" and labels["gevent_025"][i] in ("UP_FIRST", "DOWN_FIRST"):
            start = int(t) + 5
            end = start + 900
            ref = float(mid[start])
            ms = series["event_ms"]
            left = int(np.searchsorted(ms, start * 1000, side="left"))
            right = int(np.searchsorted(ms, end * 1000, side="right"))
            rows = [
                {"event_ms": int(ms[j]), "update_id": int(series["event_u"][j]), "sequence": int(series["event_seq"][j]), "mid_price": float(series["event_mid"][j]), "data_quality_status": "VALID"}
                for j in range(left, right)
            ]
            return {
                "title": f"1s range, event {labels['gevent_025'][i]} at t={t}",
                "event_ms": [row["event_ms"] for row in rows],
                "event_mid": [row["mid_price"] for row in rows],
                "second_ms": list(range(start * 1000, end * 1000 + 1, 1000)),
                "second_mid": mid[start:end + 1].tolist(),
                "upper": ref * 1.0025,
                "lower": ref * 0.9975,
                "rows": rows[:4000],
            }
    return {}


def _resolution(day, labels, grid, mask) -> list[dict]:
    rows = []
    for name, _dist in PASSAGES:
        a = np.asarray(labels[f"g1s_{name}"])[mask]
        b = np.asarray(labels[f"gevent_{name}"])[mask]
        c = np.asarray(labels[f"gtrade_{name}"])[mask]
        event_touch = np.isin(b, ("UP_FIRST", "DOWN_FIRST"))
        rows.append({
            "day": day,
            "grid": grid,
            "distance": name,
            "n": int(mask.sum()),
            "event_touch_missed_by_1s": int(np.sum(event_touch & (a == "RANGE_NO_TARGET"))),
            "class_changed_1s_vs_event": int(np.sum(a != b)),
            "class_changed_1s_vs_trade": int(np.sum(a != c)),
            "ambiguous_event": int(np.sum(b == "AMBIGUOUS")),
        })
    return rows


def _matched(stored) -> list[dict]:
    rows = []
    names = ["w300_signed", "w300_delta", "w300_opi", "w300_d100_rel_sell_end", "w300_d010_bid_end", "w300_book_bid", "w300_repl_bid_notional"]
    for day, pack in stored.items():
        times = np.asarray(pack["labels"]["t"])
        mask = np.asarray([on_grid(int(t), 900, 900) for t in times])
        idx = np.where(mask)[0]
        outcome = np.asarray(pack["labels"]["g1s_025"])[idx]
        direction = np.asarray(pack["features"]["prior_dir"])[idx]
        pairs, unmatched = match_pairs(
            _num(pack["features"]["w300_signed"])[idx],
            _num(pack["features"]["w300_vol"])[idx],
            _num(pack["features"]["w300_total"])[idx],
            outcome,
            direction,
        )
        for name in names:
            values = _num(pack["features"][name])[idx]
            if pairs:
                left = np.array([values[i] for i, _j in pairs], dtype=float)
                right = np.array([values[j] for _i, j in pairs], dtype=float)
                ok = np.isfinite(left) & np.isfinite(right)
                diff = None if not ok.any() else float(np.median(left[ok]) - np.median(right[ok]))
            else:
                diff = None
            rows.append({
                "day": day,
                "feature": name,
                "pairs": len(pairs),
                "unmatched": unmatched,
                "matched_median_diff": diff,
            })
    return rows


def _family_table(effects) -> list[dict]:
    rows = []
    families = sorted({row["family"] for row in effects})
    for family in families:
        for day in ("2026-11-26", "2026-11-27"):
            for comp in ("UP_VERSUS_DOWN", "MOVE_VERSUS_RANGE", "CONTINUATION_VERSUS_REVERSAL"):
                vals = [
                    abs(row["cohens_d"]) for row in effects
                    if row["family"] == family and row["day"] == day and row["comparison"] == comp
                    and row["grid"] == "nonoverlap_900" and row["cohens_d"] is not None
                ]
                rows.append({"family": family, "day": day, "comparison": comp, "median_abs_d": None if not vals else float(np.median(vals)), "n_features": len(vals)})
    return rows


def _window_table(effects) -> list[dict]:
    rows = []
    for width in WINDOWS:
        for day in ("2026-11-26", "2026-11-27"):
            vals = [
                abs(row["cohens_d"]) for row in effects
                if row["feature"].startswith(f"w{width}_") and row["day"] == day
                and row["comparison"] == "UP_VERSUS_DOWN" and row["grid"] == "nonoverlap_900" and row["cohens_d"] is not None
            ]
            rows.append({"window": width, "day": day, "median_abs_d": None if not vals else float(np.median(vals)), "n_features": len(vals)})
    return rows


def _repl_table(stored) -> list[dict]:
    rows = []
    for day, pack in stored.items():
        values = _num(pack["features"]["w300_repl_bid_notional"])
        outcome = np.asarray(pack["labels"]["g1s_025"])
        mask = np.asarray([on_grid(int(t), 900, 900) for t in pack["labels"]["t"]])
        zero = float(np.mean(values[mask] == 0)) if mask.any() else None
        for name in ("UP_FIRST", "DOWN_FIRST", "RANGE_NO_TARGET"):
            chosen = values[mask & (outcome == name)]
            chosen = chosen[np.isfinite(chosen)]
            rows.append({"day": day, "group": name, "n": int(chosen.size), "median_notional": None if chosen.size == 0 else float(np.median(chosen)), "share_zero_all_nonoverlap": zero})
    return rows


def _residual_table(stored) -> list[dict]:
    rows = []
    for day, pack in stored.items():
        values = _num(pack["features"]["residual_w300"])
        finite = values[np.isfinite(values)]
        rows.append({"day": day, "valid": int(finite.size), "invalid": int(np.sum(~np.isfinite(values))), "median": None if finite.size == 0 else float(np.median(finite))})
    return rows


def _robust_table(effects) -> list[dict]:
    rows = []
    names = sorted({row["feature"] for row in effects if row["grid"] == "nonoverlap_900" and row["comparison"] == "UP_VERSUS_DOWN"})
    for name in names:
        a = _one(effects, name, "2026-11-26", "UP_VERSUS_DOWN", "nonoverlap_900")
        b = _one(effects, name, "2026-11-27", "UP_VERSUS_DOWN", "nonoverlap_900")
        if a is None or b is None or a["median_diff"] is None or b["median_diff"] is None:
            continue
        rows.append({
            "feature": name,
            "family": family_of(name),
            "d_26": a["cohens_d"],
            "d_27": b["cohens_d"],
            "same_sign": (a["median_diff"] > 0 and b["median_diff"] > 0) or (a["median_diff"] < 0 and b["median_diff"] < 0),
        })
    return rows


def _feature_distributions(stored) -> list[dict]:
    rows = []
    names = ["w300_signed", "w300_vol", "w300_delta", "w300_opi", "w300_d100_rel_sell_end", "w300_book_bid", "w300_repl_bid_notional", "residual_w300"]
    for day, pack in stored.items():
        outcome = np.asarray(pack["labels"]["g1s_025"])
        for name in names:
            values = _num(pack["features"][name])
            for group in ("UP_FIRST", "DOWN_FIRST", "RANGE_NO_TARGET"):
                chosen = values[outcome == group]
                finite = chosen[np.isfinite(chosen)]
                rows.append({
                    "feature_name": name,
                    "date": day,
                    "outcome_group": group,
                    "valid_count": int(finite.size),
                    "invalid_count": int(np.sum(~np.isfinite(chosen))),
                    "median": None if finite.size == 0 else float(np.median(finite)),
                    "mean": None if finite.size == 0 else float(np.mean(finite)),
                    "p10": None if finite.size == 0 else float(np.quantile(finite, 0.1)),
                    "p25": None if finite.size == 0 else float(np.quantile(finite, 0.25)),
                    "p75": None if finite.size == 0 else float(np.quantile(finite, 0.75)),
                    "p90": None if finite.size == 0 else float(np.quantile(finite, 0.9)),
                    "standard_deviation": None if finite.size < 2 else float(np.std(finite, ddof=1)),
                })
    return rows


def _redundancy(effects, prior) -> list[dict]:
    rows = []
    for day, base in prior.items():
        for family in ("OPI", "STATIC_BOOK", "DEPTH_NORMALIZED_PRESSURE", "DYNAMIC_BOOK", "REPLENISHMENT", "STATIC_ZONE"):
            vals = [
                abs(row["cohens_d"]) for row in effects
                if row["family"] == family and row["day"] == day and row["comparison"] == "UP_VERSUS_DOWN"
                and row["grid"] == "nonoverlap_900" and row["cohens_d"] is not None
            ]
            rows.append({"day": day, "family": family, "median_abs_d": None if not vals else float(np.median(vals)), "prior_return_abs_d": base})
    return rows


def _samples(stored) -> None:
    rows = []
    for day, pack in stored.items():
        for i, t in enumerate(pack["labels"]["t"]):
            if not on_grid(int(t), 900, 900):
                continue
            rows.append({
                "day": day,
                "t": int(t),
                "group_025": pack["labels"]["g1s_025"][i],
                "group_050": pack["labels"]["g1s_050"][i],
                "group_025_event": pack["labels"]["gevent_025"][i],
                "ret_900": pack["labels"]["ret_900"][i],
                "signed_300": pack["features"]["w300_signed"][i],
                "delta_300": pack["features"]["w300_delta"][i],
                "opi_300": pack["features"]["w300_opi"][i],
                "rel_sell_100": pack["features"]["w300_d100_rel_sell_end"][i],
                "book_bid_300": pack["features"]["w300_book_bid"][i],
                "repl_bid_300": pack["features"]["w300_repl_bid_notional"][i],
            })
    _write_dicts(OUT / "nonoverlap_feature_outcome_sample.csv", rows)


def _check_day27(series) -> dict:
    stored_r = pq.read_table(ROOT / "results/dlr_p2/liquidity_resistance_1s.parquet", columns=["resistance_down_100"]).column(0).to_numpy(zero_copy_only=False)
    stored_b = pq.read_table(ROOT / "results/dlr_p2b/dynamic_liquidity_features.parquet", columns=["book_bid_h1"]).column(0).to_numpy(zero_copy_only=False)
    got_r = series["resistance"][:, DIST_KEYS.index("100"), 1]
    got_b = series["book"][:, DIST_KEYS.index("100"), 1]
    return {"max_abs_resistance_diff": _max_diff(stored_r, got_r), "max_abs_book_diff": _max_diff(stored_b, got_b)}


def _max_diff(stored, got) -> float:
    stored = np.asarray(stored, dtype=float)
    got = np.asarray(got, dtype=float)
    mask = np.isfinite(stored) & np.isfinite(got)
    if not mask.any():
        return 1e9
    return float(np.max(np.abs(stored[mask] - got[mask])))


def _crash_overlap(t: int) -> bool:
    start = t + 5
    end = start + 900
    return start < CRASH[1] and end > CRASH[0]


def _one(rows, feature, day, comparison, grid):
    for row in rows:
        if row["feature"] == feature and row["day"] == day and row["comparison"] == comparison and row["grid"] == grid:
            return row
    return None


def _num(values) -> np.ndarray:
    return np.asarray([np.nan if item is None else item for item in values], dtype=float)


def _write_table(path: Path, frame_dict: dict) -> None:
    columns = {}
    for key, values in frame_dict.items():
        sample = next((item for item in values if item is not None), None)
        if isinstance(sample, str):
            columns[key] = ["" if item is None else item for item in values]
        else:
            columns[key] = [np.nan if item is None else float(item) for item in values]
    pq.write_table(pa.table(columns), path)


def _write_dicts(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    keys = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)


def _inventory() -> dict:
    return {
        "book": "src/dlr_p2/book.py ResearchBook via src/dlr_p2/replay.py _apply",
        "resistance": "src/dlr_p2b/decomposition.py band_notional and limits",
        "split": "src/dlr_p2b/decomposition.py decompose_side. Total = window shift + book change.",
        "opi": "backtester/short/dashboard/research_charts/orderflow_price_impact_v1.py compute_opi_metrics",
        "cvd": "backtester/short/dashboard/research_charts/orderflow_indicators.py apply_cvd on one-second bars",
        "price_ma": "NOT_AVAILABLE",
        "absolute_order_lifetime": "METHODOLOGICAL_LIMITATION. The archive has aggregated levels, not order ids.",
        "pools_and_market_structure": "Not used in the fingerprint groups.",
    }


def _p3_audit() -> list[dict]:
    return [
        {"requested_feature": "five observation windows in the state score", "implemented_feature": "PRIMARY_W = 300 only", "original_module": "src/dlr_p3/evaluate.py", "original_function": "build_rows", "status": "IMPLEMENTED_PARTIAL"},
        {"requested_feature": "seven distances and four depth normalizations", "implemented_feature": "state score uses dist_100 start depth", "original_module": "src/dlr_p3/evaluate.py", "original_function": "build_rows", "status": "IMPLEMENTED_PARTIAL"},
        {"requested_feature": "absorption without a one-sided contradiction", "implemented_feature": "downward_impact = max(-price_return, 0)", "original_module": "src/dlr_p3/measure.py", "original_function": "directional_impact", "status": "METHODOLOGICAL_LIMITATION"},
        {"requested_feature": "replenishment with separation", "implemented_feature": "count >= 1, true in every scored 5-minute window", "original_module": "src/dlr_p3/evaluate.py", "original_function": "build_rows", "status": "METHODOLOGICAL_LIMITATION"},
        {"requested_feature": "H1 and H6 as different developments", "implemented_feature": "H1-A and H6-A are the same predicate", "original_module": "src/dlr_p3/measure.py", "original_function": "hypothesis_flags", "status": "METHODOLOGICAL_LIMITATION"},
        {"requested_feature": "event-level first passage", "implemented_feature": "published labels use the 1-second mid", "original_module": "src/dlr_p3/evaluate.py", "original_function": "_future", "status": "IMPLEMENTED_PARTIAL"},
        {"requested_feature": "canonical OPI", "implemented_feature": "compute_opi_metrics", "original_module": "orderflow_price_impact_v1.py", "original_function": "compute_opi_metrics", "status": "IMPLEMENTED_VERIFIED"},
        {"requested_feature": "causal book split", "implemented_feature": "decompose_side", "original_module": "src/dlr_p2b/decomposition.py", "original_function": "decompose_side", "status": "IMPLEMENTED_VERIFIED"},
    ]


def _finish(status: str, reason: str, peak: int, summary: dict | None = None) -> None:
    payload = {"status": status, "reason": reason, "peak_kb": peak}
    if summary:
        payload.update({
            "candidates": summary["candidates"],
            "effect_rows": summary["effect_rows"],
            "prior_abs_d": summary["prior_abs_d"],
            "volatility_features": summary["volatility_features"],
        })
        write_reports(summary | payload)
        _zip()
    artifact_bytes = sum(path.stat().st_size for path in OUT.rglob("*") if path.is_file())
    artifact_bytes += sum(path.stat().st_size for path in CHARTS.rglob("*") if path.is_file())
    payload["artifact_bytes"] = artifact_bytes
    (OUT / "dlr_p3a_summary.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    (OUT / "resource_usage.json").write_text(json.dumps({"peak_kb": peak, "artifact_bytes": artifact_bytes, "replay_processes": 1}, indent=2), encoding="utf-8")


def _zip() -> None:
    target = ROOT / "audits/DLR_P3A_RESEARCH_EXPORT.zip"
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for folder in (CHARTS, ROOT / "reports", ROOT / "src/dlr_p3a", ROOT / "tests/dlr_p3a", ROOT / "configs"):
            for path in folder.rglob("*"):
                if not path.is_file():
                    continue
                rel = path.relative_to(ROOT).as_posix()
                if "dlr_p3a" in rel or path.name.startswith("DLR_P3A"):
                    archive.write(path, rel)
        for path in OUT.glob("*.csv"):
            archive.write(path, path.relative_to(ROOT).as_posix())
        for path in OUT.glob("*.json"):
            archive.write(path, path.relative_to(ROOT).as_posix())
        archive.write(OUT / "test_results.txt", "results/dlr_p3a/test_results.txt")
    print(f"ZIP {target} {target.stat().st_size}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
