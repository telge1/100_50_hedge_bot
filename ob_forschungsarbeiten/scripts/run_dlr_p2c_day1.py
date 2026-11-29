"""Day-1 causality audit. Writes P2C files only. Does not open the second day."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dlr_p2c.day1_audit import (
    baselines,
    build_event_table,
    context_split,
    crash_split,
    load_events,
    load_series,
    overlap_audit,
    rate_grid,
    sample_paths,
    stable_split,
    threshold_values,
)

SERIES = ROOT / "results/dlr_p2b/dynamic_liquidity_features.parquet"
EVENTS = ROOT / "results/dlr_p2b/exploratory_event_response.csv"
OUT = ROOT / "results/dlr_p2c"
CONFIG = ROOT / "configs/dlr_p2c_frozen_replication_config.json"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    series = load_series(SERIES)
    events = load_events(EVENTS)
    rows, audit = build_event_table(series, events)
    grid = rate_grid(rows)
    context = context_split(rows)
    stable = stable_split(rows)
    crash = crash_split(rows)
    base, match = baselines(series, rows)
    overlap = overlap_audit(rows)
    thresholds = threshold_values(series)
    samples = sample_paths(series, rows)
    _write_events(rows)
    _write_csv(OUT / "delay_sensitivity.csv", [item for item in grid if item["variant"] == "causal"])
    _write_csv(OUT / "concurrent_return_analysis.csv", context)
    _write_csv(OUT / "stable_price_event_analysis.csv", stable)
    _write_csv(OUT / "crash_exclusion_analysis.csv", crash)
    _write_csv(OUT / "baseline_comparison.csv", base + match["by_category"])
    (OUT / "original_event_calculation_audit.json").write_text(
        json.dumps(_calculation_audit(audit), indent=2),
        encoding="utf-8",
    )
    (OUT / "causality_audit.json").write_text(
        json.dumps({"reproduction": audit, "rates": grid, "samples": samples}, indent=2),
        encoding="utf-8",
    )
    (OUT / "overlap_and_clustering_audit.json").write_text(json.dumps(overlap, indent=2), encoding="utf-8")
    frozen = _frozen(thresholds)
    if CONFIG.exists():
        raise SystemExit("Frozen config already exists and must not be overwritten.")
    CONFIG.write_text(json.dumps(frozen, indent=2) + "\n", encoding="utf-8")
    digest = hashlib.sha256(CONFIG.read_bytes()).hexdigest()
    (OUT / "threshold_freeze_audit.json").write_text(
        json.dumps(
            {
                "frozen_config": str(CONFIG),
                "sha256": digest,
                "created_utc": frozen["created_utc"],
                "thresholds": thresholds,
                "note": "Hash is of the file bytes. The config is not edited after this hash.",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(json.dumps({"events": audit["events"], "reproduced": audit["p2b_returns_reproduced"], "max_diff": audit["max_abs_diff_vs_p2b_csv"], "sha256": digest, "crash_events": audit["inside_crash_14_15_15_15"]}, indent=2))


def _write_events(rows: list[dict]) -> None:
    fields = [
        "event_id",
        "event_category",
        "event_start_utc",
        "event_end_utc",
        "earliest_information_time_utc",
        "mid_before",
        "mid_after",
        "concurrent_return_pct",
        "original_return_5s",
        "corrected_return_5s",
        "original_return_10s",
        "corrected_return_10s",
        "original_return_30s",
        "corrected_return_30s",
        "original_return_60s",
        "corrected_return_60s",
        "original_return_300s",
        "corrected_return_300s",
        "original_return_900s",
        "corrected_return_900s",
    ]
    for delay in (0, 1, 2, 5, 10):
        for horizon in (5, 10, 30, 60, 300, 900):
            fields.append(f"delay_{delay}_return_{horizon}s")
    with (OUT / "corrected_original_events.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields = []
    for row in rows:
        for key in row:
            if key not in fields and not isinstance(row[key], (dict, list)):
                fields.append(key)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _calculation_audit(audit: dict) -> dict:
    return {
        "source_file": "ob_forschungsarbeiten/src/dlr_p2b/summarize.py",
        "functions": ["largest_events", "_event_row", "_decluster", "_window_stat", "attach_paths"],
        "call_chain": [
            "pass_day.stream_day stores book_bid[idx] for the change from the book at idx-1 to the book at idx",
            "largest_events selects the 20 most negative or positive book_change values per side",
            "_event_row sets from_idx = idx - 1 and mid_before = mid[from_idx]",
            "_decluster sorts by absolute book_change and drops events within 60 seconds, inside one category",
            "_window_stat forward return is mid[from_idx + h] / mid[from_idx] - 1",
        ],
        "imports": [
            "src.dlr_p2.book.ResearchBook",
            "src.dlr_p2.parse.iter_archive",
            "src.dlr_p2.replay._apply",
            "src.dlr_p2.resistance._bounds via src.dlr_p2b.decomposition",
        ],
        "event_start": "T0 = from_utc = the second that contains the deltas. Book B0 is the book at the start of T0.",
        "event_end": "T1 = T0 + 1 second. Book B1 is the book at the start of T1. The change is first known at T1.",
        "mid_before": "mid of B0, at T0.",
        "original_future_return": "Starts at T0, so it includes the concurrent move from T0 to T1 and ends at T0+h, which is only h-1 seconds after T1.",
        "not_a_hidden_future_book": "The book feature itself uses only B0 and B1. The timing error is in the return base and the window, not in the liquidity feature.",
        "reproduction": audit,
    }


def _frozen(thresholds: dict) -> dict:
    return {
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pilot_day": "2026-11-27",
        "replication_day_rule": "Prefer 2026-11-26 if the archive and trades are technically usable. Else walk backward through 2026-11-25, 2026-11-24, 2026-11-23. Do not choose by volatility, return, or event count.",
        "primary_hypotheses": {
            "H1": "BID_DECREASE predicts a negative future return",
            "H2": "ASK_INCREASE predicts a negative future return",
        },
        "primary_threshold": "absolute P99 of abs(book_change) on the pilot day, per side, all finite 1-second observations",
        "primary_horizon_s": 5,
        "primary_delay_s": 1,
        "secondary_horizons_s": [5, 10, 30, 60, 300, 900],
        "delays_s": [0, 1, 2, 5, 10],
        "categories": ["bid_decrease", "ask_decrease", "bid_increase", "ask_increase"],
        "expected_direction": {
            "bid_decrease": "down",
            "ask_decrease": "up",
            "bid_increase": "up",
            "ask_increase": "down",
        },
        "absolute_thresholds_usdt": thresholds["absolute_usdt"],
        "relative_thresholds": thresholds["relative"],
        "event_rule": "A second T1 qualifies when abs(book_change of that side) is at least the frozen threshold and the sign matches the category. Reference depth for the relative rule is the same side at T0.",
        "decluster": {
            "replication_primary": "Forward first-eligible, cross-category, gap 60 seconds. No magnitude sort and no future return.",
            "diagnostic_retrospective_top20": "Allowed only as a labeled diagnostic, not as confirmation.",
        },
        "context_rule": "10-second return ending at T0. Flat if the absolute mid change is at most 2 ticks.",
        "flat_not_a_hit": True,
        "invalid_not_zero": True,
        "baselines": ["unconditional", "momentum_5_10_30_60", "concurrent_sign", "trade_delta_sign", "static_imbalance_sign", "book_change_category", "matched_controls_seed_20261127"],
        "no_threshold_refit_on_replication_day": True,
    }


if __name__ == "__main__":
    main()
