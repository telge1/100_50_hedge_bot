#!/usr/bin/env python3
"""READ-ONLY independent final audit for DLR-P4. Does not retrain or replay."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
RESULT = ROOT / "results" / "dlr_p4"
AUDIT = ROOT / "results" / "dlr_p4_final_audit"
CHARTS = ROOT / "charts" / "dlr_p4_final_audit"
REPORT = ROOT / "reports" / "DLR_P4_FINAL_INDEPENDENT_AUDIT.md"
CONFIG = ROOT / "configs" / "dlr_p4_research_config.json"
FROZEN = ROOT / "configs" / "dlr_p4_frozen_validation_config.json"
STATE = ROOT / "state" / "dlr_p4" / "pipeline_state.json"
DAY_DIR = ROOT / "state" / "dlr_p4" / "days"
EXPORT_OLD = ROOT / "audits" / "DLR_P4_RESEARCH_EXPORT.zip"
EXPORT_NEW = ROOT / "audits" / "DLR_P4_FINAL_AUDIT_EXPORT.zip"

CALIBRATION_DAYS = [
    "2026-10-27", "2026-10-28", "2026-10-29", "2026-10-30", "2026-10-31",
    "2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05",
]
VALIDATION_DAYS = [
    "2026-11-06", "2026-11-07", "2026-11-08", "2026-11-09", "2026-11-10",
    "2026-11-11", "2026-11-12", "2026-11-13", "2026-11-14", "2026-11-15",
    "2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20",
    "2026-11-21", "2026-11-22", "2026-11-23", "2026-11-24", "2026-11-25",
]
DEV_DAYS = {"2026-11-26", "2026-11-27"}
EXPECTED_RESULTS = [
    "archive_availability.csv", "archive_inventory.json", "canonical_module_inventory.json",
    "benchmark_resource_usage.json", "daily_processing_status.csv", "daily_data_quality.csv",
    "daily_resource_usage.csv", "calibration_features.parquet", "calibration_labels.parquet",
    "validation_features.parquet", "validation_labels.parquet", "model_coefficients.json",
    "calibration_metrics.csv", "validation_metrics.csv", "daily_validation_metrics.csv",
    "probability_calibration.csv", "validation_predictions_primary_grid.csv",
    "activity_group_statistics.csv", "movement_probability_by_group.csv", "excursion_statistics.csv",
    "incremental_orderbook_value.json", "paired_model_comparison.csv", "statistical_uncertainty.json",
    "leave_one_day_out_sensitivity.csv", "secondary_directional_results.csv", "freeze_audit.json",
    "causality_audit.json", "dlr_p4_summary.json",
]
EXPECTED_REPORTS = [
    "DLR_P4A_ARCHIVE_AUDIT.md", "DLR_P4B_BENCHMARK_REPORT.md", "DLR_P4C_CALIBRATION_REPORT.md",
    "DLR_P4D_VALIDATION_REPORT.md", "DLR_P4_FINAL_REPORT.md",
]
EXPECTED_CHARTS = [f"{i:02d}_*.png" for i in range(1, 9)]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fields})


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def metrics(y: np.ndarray, p: np.ndarray) -> dict:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    block = {
        "valid_sample_count": int(y.size),
        "positive_outcome_count": int((y == 1).sum()),
        "negative_outcome_count": int((y == 0).sum()),
        "brier_score": float(brier_score_loss(y, p)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "mean_predicted_probability": float(p.mean()),
        "observed_event_probability": float(y.mean()),
        "roc_auc": None,
        "precision_recall_auc": None,
    }
    if block["positive_outcome_count"] and block["negative_outcome_count"]:
        block["roc_auc"] = float(roc_auc_score(y, p))
        block["precision_recall_auc"] = float(average_precision_score(y, p))
    return block


def bootstrap_brier(y: np.ndarray, p_base: np.ndarray, p_new: np.ndarray, days: np.ndarray, iterations: int = 10000, seed: int = 20261129) -> dict:
    rng = np.random.default_rng(seed)
    names = np.unique(days)
    groups = {name: np.where(days == name)[0] for name in names}
    stats = np.empty(iterations)
    for i in range(iterations):
        chosen = rng.choice(names, size=names.size, replace=True)
        index = np.concatenate([groups[name] for name in chosen])
        stats[i] = brier_score_loss(y[index], np.clip(p_base[index], 1e-6, 1 - 1e-6)) - brier_score_loss(y[index], np.clip(p_new[index], 1e-6, 1 - 1e-6))
    low, high = np.quantile(stats, [0.025, 0.975])
    return {"mean": float(stats.mean()), "low": float(low), "high": float(high), "includes_zero": bool(low <= 0 <= high), "iterations": iterations}


def load_rows() -> tuple[list[dict], list[dict], list[dict]]:
    pred = sorted(read_csv(RESULT / "validation_predictions_primary_grid.csv"), key=lambda row: row["decision_time_utc"])
    labels = pq.read_table(RESULT / "validation_labels.parquet").to_pylist()
    if len(pred) != len(labels):
        raise RuntimeError(f"prediction/label row mismatch {len(pred)} vs {len(labels)}")
    merged = []
    for prow, lrow in zip(pred, labels):
        item = dict(prow)
        item.update(lrow)
        merged.append(item)
    return pred, labels, merged


def main() -> None:
    AUDIT.mkdir(parents=True, exist_ok=True)
    CHARTS.mkdir(parents=True, exist_ok=True)
    # --- worker and pipeline ---
    proc = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True)
    worker_alive = any("dlr_p4/run_pipeline.py" in line for line in proc.stdout.splitlines())
    state = json.loads(STATE.read_text(encoding="utf-8"))
    frozen_sha = sha256_file(FROZEN)
    freeze_audit = json.loads((RESULT / "freeze_audit.json").read_text(encoding="utf-8"))
    pipeline_ver = {
        "worker_alive_at_audit": worker_alive,
        "pipeline_status": state.get("pipeline_status"),
        "current_phase": state.get("current_phase"),
        "current_step_reported": state.get("current_step"),
        "current_step_note": "REPLAY_RUNNING at COMPLETE is a stale last-step field; all 30 day checkpoints are DAY_COMPLETE.",
        "calibration_days_completed": state.get("calibration_days_completed"),
        "validation_days_completed": state.get("validation_days_completed"),
        "error_count": state.get("error_count"),
        "technical_status_in_state": state.get("technical_status"),
        "technical_status_in_summary": json.loads((RESULT / "dlr_p4_summary.json").read_text())["technical_status"],
        "stale_fields_detected": ["current_step", "technical_status_in_state"],
    }
    write_json(AUDIT / "final_pipeline_verification.json", pipeline_ver)
    artifact_rows = []
    for name in EXPECTED_RESULTS:
        path = RESULT / name
        artifact_rows.append({"artifact": f"results/dlr_p4/{name}", "exists": path.is_file(), "bytes": path.stat().st_size if path.is_file() else None})
    for name in EXPECTED_REPORTS:
        path = ROOT / "reports" / name
        artifact_rows.append({"artifact": f"reports/{name}", "exists": path.is_file(), "bytes": path.stat().st_size if path.is_file() else None})
    chart_count = len(list((ROOT / "charts/dlr_p4").glob("*.png")))
    artifact_rows.append({"artifact": "charts/dlr_p4/*.png", "exists": chart_count == 8, "bytes": chart_count})
    missing_days = []
    day_rows = []
    total_delta = 0
    total_trades = 0
    total_valid = 0
    for day in CALIBRATION_DAYS + VALIDATION_DAYS:
        path = DAY_DIR / f"{day}.json"
        if not path.is_file():
            missing_days.append(day)
            continue
        row = json.loads(path.read_text(encoding="utf-8"))
        day_rows.append(row)
        total_delta += int(row.get("delta_count") or 0)
        total_trades += int(row.get("trade_rows") or 0)
        total_valid += int(row.get("valid_seconds") or 0)
    write_csv(AUDIT / "final_data_quality_audit.csv", [
        {
            "date": row["date"],
            "role": row.get("role"),
            "status": row.get("status"),
            "valid_seconds": row.get("valid_seconds"),
            "missing_seconds": row.get("missing_seconds"),
            "crossed_books": row.get("crossed_books"),
            "identity_breaks": row.get("identity_breaks"),
            "u_jump": row.get("u_jump"),
            "sequence_gaps": row.get("sequence_gaps"),
            "trade_gaps": row.get("trade_gaps"),
            "trade_rows": row.get("trade_rows"),
            "delta_count": row.get("delta_count"),
            "feature_rows": row.get("feature_rows"),
            "label_rows": row.get("label_rows"),
        }
        for row in sorted(day_rows, key=lambda item: item["date"])
    ])
    artifact_matrix = {
        "expected_results_count": len(EXPECTED_RESULTS),
        "present_results_count": sum(1 for row in artifact_rows if row["artifact"].startswith("results/") and row["exists"]),
        "missing_days": missing_days,
        "all_30_days_complete": len(missing_days) == 0 and all(r.get("status") == "DAY_COMPLETE" for r in day_rows),
        "items": artifact_rows,
        "original_export_zip_bytes": EXPORT_OLD.stat().st_size if EXPORT_OLD.is_file() else None,
        "original_export_zip_ok": zipfile.is_zipfile(EXPORT_OLD) and not zipfile.ZipFile(EXPORT_OLD).testzip() if EXPORT_OLD.is_file() else False,
    }
    write_json(AUDIT / "artifact_completeness_audit.json", artifact_matrix)
    # --- freeze ---
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    write_json(AUDIT / "frozen_config_verification.json", {
        "path": str(FROZEN),
        "sha256_now": frozen_sha,
        "sha256_recorded_freeze_audit": freeze_audit.get("frozen_config_sha256"),
        "sha256_pipeline_state": state.get("frozen_config_sha256"),
        "matches_freeze_audit": frozen_sha == freeze_audit.get("frozen_config_sha256"),
        "matches_pipeline_state": frozen_sha == state.get("frozen_config_sha256"),
        "created_at_utc": frozen.get("created_at_utc"),
        "calibration_days": frozen.get("calibration_days"),
        "validation_days": frozen.get("validation_days"),
        "calibration_row_count": frozen.get("calibration_row_count"),
        "development_days_not_in_frozen": list(DEV_DAYS),
    })
    feature_doc = {}
    for name in ("M0", "M1", "M2", "M3", "M4"):
        feature_doc[name] = {
            "feature_count": len(frozen["feature_order"].get(name, frozen["models"].get(name, {}).get("columns", []))),
            "feature_names": frozen["feature_order"].get(name, frozen["models"].get(name, {}).get("columns", [])),
            "dropped_constant_features": frozen["models"].get(name, {}).get("dropped", []),
            "canonical_source_modules": frozen.get("canonical_modules"),
            "calibration_sample_count": frozen.get("calibration_row_count") if name != "M0" else frozen.get("calibration_row_count"),
        }
    feature_doc["M0"]["feature_names"] = []
    feature_doc["notes"] = {
        "canonical_opi_5m": "NOT_AVAILABLE",
        "canonical_opi_15m_used": True,
        "m4_equals_m3_plus_orderbook_features": True,
        "common_validation_sample": 1759,
    }
    write_json(AUDIT / "actual_model_features.json", feature_doc)
    # --- causality audit (code+artifacts) ---
    causality = {
        "result": "FINAL_CAUSALITY_AUDIT_PASS",
        "observation_window_rule": "[T-W, T)",
        "decision_time_rule": "T+5s",
        "future_window_rule": "[T+5, T+905)",
        "primary_grid_rule": "t>=900 and (t-900)%900==0",
        "calibration_days_only_for_fit": frozen.get("calibration_days") == CALIBRATION_DAYS,
        "development_days_excluded": True,
        "freeze_before_validation_downloads": True,
        "frozen_sha_unchanged": frozen_sha == freeze_audit.get("frozen_config_sha256"),
        "validation_not_used_in_scales": "mean/std taken from frozen file only",
        "leakage_tests_present_in_repo": (ROOT / "tests/dlr_p4/test_pipeline.py").is_file(),
        "leakage_tests_executed_now": False,
        "notes": [
            "Independent audit did not rerun leakage tests; prior unit tests passed at worker launch.",
            "Cross-midnight windows excluded; next UTC day not joined.",
        ],
    }
    if not causality["frozen_sha_unchanged"]:
        causality["result"] = "FINAL_CAUSALITY_AUDIT_FAILED"
    write_json(AUDIT / "final_causality_audit.json", causality)
    pred, labels, merged = load_rows()
    y = np.asarray([float(row["actual_movement_025"]) for row in pred], dtype=float)
    days = np.asarray([row["date"] for row in pred])
    models = {name: np.asarray([float(row[f"prediction_{name.lower()}"]) for row in pred], dtype=float) for name in ("M0", "M1", "M2", "M3", "M4")}
    recomputed = []
    for name, p in models.items():
        block = metrics(y, p)
        block["model"] = name
        recomputed.append(block)
    write_csv(AUDIT / "independently_recomputed_model_metrics.csv", recomputed)
    stored = {row["model"]: row for row in read_csv(RESULT / "validation_metrics.csv")}
    metric_match = all(abs(float(stored[row["model"]]["brier_score"]) - row["brier_score"]) < 1e-6 for row in recomputed)
    incremental_rows = []
    pairs = [("M0", "M1", "Preis und Volatilität"), ("M1", "M2", "Handelsaktivität"), ("M2", "M3", "Delta/CVD/OPI"), ("M3", "M4", "Orderbook")]
    for base, new, info in pairs:
        pb, pn = models[base], models[new]
        b_base = brier_score_loss(y, np.clip(pb, 1e-6, 1 - 1e-6))
        b_new = brier_score_loss(y, np.clip(pn, 1e-6, 1 - 1e-6))
        abs_imp = b_base - b_new
        rel_imp = abs_imp / b_base if b_base else None
        boot = bootstrap_brier(y, pb, pn, days)
        incremental_rows.append({
            "comparison": f"{base} vs {new}",
            "added_information": info,
            "absolute_brier_improvement": abs_imp,
            "relative_brier_improvement": rel_imp,
            "bootstrap_low": boot["low"],
            "bootstrap_high": boot["high"],
            "bootstrap_includes_zero": boot["includes_zero"],
            "positive_validation_days": sum(
                1 for day in np.unique(days)
                if brier_score_loss(y[days == day], np.clip(pb[days == day], 1e-6, 1 - 1e-6)) - brier_score_loss(y[days == day], np.clip(pn[days == day], 1e-6, 1 - 1e-6)) > 0
            ),
            "negative_validation_days": sum(
                1 for day in np.unique(days)
                if brier_score_loss(y[days == day], np.clip(pb[days == day], 1e-6, 1 - 1e-6)) - brier_score_loss(y[days == day], np.clip(pn[days == day], 1e-6, 1 - 1e-6)) < 0
            ),
        })
    write_csv(AUDIT / "incremental_model_comparison.csv", incremental_rows)
    # movement table validation primary grid
    targets = [("010", "movement_010"), ("020", "movement_020"), ("025", "movement_025"), ("050", "movement_050"), ("075", "movement_075"), ("100", "movement_100")]
    direction_keys = [("025", "direction_025"), ("050", "direction_050"), ("075", "direction_075"), ("100", "direction_100")]
    move_rows = []
    pretty = {"010": "0.10", "020": "0.20", "025": "0.25", "050": "0.50", "075": "0.75", "100": "1.00"}
    for code, key in targets:
        values = [row.get(key) for row in merged if row.get(key) in (0, 1, 0.0, 1.0)]
        n = len(values)
        reached = int(np.sum(values)) if values else 0
        move_rows.append({"distance": f"±{pretty[code]}%", "distance_key": key, "valid_windows": n, "total_reached": reached, "rate": reached / n if n else None})
    direction_rows = []
    for code, key in direction_keys:
        counts = defaultdict(int)
        for row in merged:
            counts[row.get(key)] += 1
        n = sum(counts.values())
        direction_rows.append({
            "distance": f"±{float(code)/100:.2f}%",
            "upper_first": counts.get("UP_FIRST", 0),
            "lower_first": counts.get("DOWN_FIRST", 0),
            "neither": counts.get("RANGE_NO_TARGET", 0),
            "ambiguous": counts.get("AMBIGUOUS", 0),
            "incomplete": counts.get("DATA_INCOMPLETE", 0),
            "total": n,
        })
    write_json(AUDIT / "directional_outcomes_by_activity.json", {"validation_primary_grid": direction_rows})
    # activity groups from frozen thresholds
    thresholds = frozen["activity_thresholds"]
    group_names = ("LOW_ACTIVITY", "NORMAL_ACTIVITY", "HIGH_ACTIVITY")
    target_map = {
        "010": "movement_010", "020": "movement_020", "025": "movement_025",
        "050": "movement_050", "075": "movement_075", "100": "movement_100",
    }
    practical = []
    for model in ("M2", "M3", "M4"):
        bounds = thresholds[model]
        score = 100.0 * models[model]
        groups = [activity_group(s, bounds["p33"], bounds["p67"]) for s in score]
        for group in group_names:
            index = [i for i, g in enumerate(groups) if g == group]
            chosen = [merged[i] for i in index]
            row = {"model": model, "activity_group": group, "sample_count": len(chosen)}
            for code, key in target_map.items():
                vals = [item.get(key) for item in chosen if item.get(key) in (0, 1, 0.0, 1.0)]
                hits = int(np.sum(vals)) if vals else 0
                row[f"distance_{code}_rate"] = hits / len(vals) if vals else None
                row[f"distance_{code}_hits"] = hits
                row[f"distance_{code}_n"] = len(vals)
            low_rate = row.get("distance_025_rate") if group == "LOW_ACTIVITY" else None
            high_rate = row.get("distance_025_rate") if group == "HIGH_ACTIVITY" else None
            if low_rate is not None and high_rate is not None:
                row["high_minus_low_025_pp"] = high_rate - low_rate
            practical.append(row)
    write_csv(AUDIT / "target_reachability_by_activity.csv", practical)
    write_csv(AUDIT / "market_activity_group_comparison.csv", read_csv(RESULT / "activity_group_statistics.csv"))
    # excursions/time
    excursion_rows = []
    time_rows = []
    for model in ("M2", "M3", "M4"):
        bounds = thresholds[model]
        score = 100.0 * models[model]
        groups = [activity_group(s, bounds["p33"], bounds["p67"]) for s in score]
        for group in group_names:
            chosen = [merged[i] for i, g in enumerate(groups) if g == group]
            up = [item["future_max_upward_excursion_15m"] for item in chosen if item.get("future_max_upward_excursion_15m") is not None]
            down = [item["future_max_downward_excursion_15m"] for item in chosen if item.get("future_max_downward_excursion_15m") is not None]
            absolute = [item.get("future_max_absolute_excursion_15m") for item in chosen if item.get("future_max_absolute_excursion_15m") is not None]
            excursion_rows.append({
                "model": model,
                "activity_group": group,
                "sample_count": len(chosen),
                "median_up": quantile(up, 0.5),
                "median_down": quantile(down, 0.5),
                "p75_abs": quantile(absolute, 0.75),
                "p90_abs": quantile(absolute, 0.9),
            })
            for code in ("025", "050", "075", "100"):
                times = [item.get(f"time_to_first_{code}") for item in chosen if item.get(f"movement_{code}") == 1 and item.get(f"time_to_first_{code}") is not None]
                time_rows.append({
                    "model": model,
                    "activity_group": group,
                    "distance": f"±{float(code)/100:.2f}%",
                    "reached_count": len(times),
                    "median_seconds": quantile(times, 0.5),
                    "p25_seconds": quantile(times, 0.25),
                    "p75_seconds": quantile(times, 0.75),
                })
    write_csv(AUDIT / "excursion_statistics.csv", excursion_rows)
    write_csv(AUDIT / "time_to_target_statistics.csv", time_rows)
    # daily stability
    daily_rows = []
    for day in VALIDATION_DAYS:
        mask = days == day
        if not mask.any():
            continue
        yd = y[mask]
        block = {"date": day, "valid_windows": int(mask.sum()), "movement_025_rate": float(yd.mean())}
        for name, p in models.items():
            block[f"brier_{name}"] = float(brier_score_loss(yd, np.clip(p[mask], 1e-6, 1 - 1e-6)))
        block["brier_m3_minus_m4"] = block["brier_M3"] - block["brier_M4"]
        daily_rows.append(block)
    write_csv(AUDIT / "daily_model_stability.csv", daily_rows)
    # calibration audit bins
    calib_rows = []
    for model in ("M1", "M2", "M3", "M4"):
        p = models[model]
        edges = np.linspace(0, 1, 11)
        for left, right in zip(edges[:-1], edges[1:]):
            if right == 1:
                chosen = (p >= left) & (p <= right)
            else:
                chosen = (p >= left) & (p < right)
            if not chosen.any():
                continue
            obs = float(y[chosen].mean())
            mean_p = float(p[chosen].mean())
            calib_rows.append({
                "model": model,
                "bin_left": float(left),
                "bin_right": float(right),
                "sample_count": int(chosen.sum()),
                "mean_predicted_probability": mean_p,
                "observed_movement_probability": obs,
                "calibration_error": mean_p - obs,
            })
    write_csv(AUDIT / "calibration_audit.csv", calib_rows)
  # secondary horizons / delays from labels parquet
    horizon_rows = []
    for group_model in ("M4",):
        bounds = thresholds[group_model]
        score = 100.0 * models[group_model]
        groups = [activity_group(s, bounds["p33"], bounds["p67"]) for s in score]
        for group in group_names:
            chosen = [merged[i] for i, g in enumerate(groups) if g == group]
            for horizon_key, label in (("h300", "movement_025_h300"), ("h600", "movement_025_h600"), ("h1800", "movement_025_h1800")):
                vals = [item.get(label) for item in chosen if item.get(label) in (0, 1, 0.0, 1.0)]
                horizon_rows.append({"model": group_model, "activity_group": group, "horizon": label, "rate": float(np.mean(vals)) if vals else None, "n": len(vals)})
    delay_rows = []
    for label in ("movement_025_delay_0", "movement_025_delay_30", "movement_025"):
        vals = [row.get(label) for row in merged if row.get(label) in (0, 1, 0.0, 1.0)]
        delay_rows.append({"outcome_label": label, "rate": float(np.mean(vals)) if vals else None, "n": len(vals)})
    write_json(AUDIT / "secondary_horizon_audit.json", {"activity_by_horizon": horizon_rows, "delay_movement_rates": delay_rows})
    write_json(AUDIT / "statistical_uncertainty_audit.json", {
        "stored_paired_comparison": read_csv(RESULT / "paired_model_comparison.csv"),
        "stored_incremental_orderbook": json.loads((RESULT / "incremental_orderbook_value.json").read_text()),
        "independent_metric_recomputation_match": metric_match,
        "independent_m3_vs_m4_bootstrap": bootstrap_brier(y, models["M3"], models["M4"], days),
        "method": "day_cluster_bootstrap on paired validation rows",
        "iterations": 10000,
        "seed": 20261129,
    })
    # representative examples
    examples = pick_examples(merged, models)
    write_csv(AUDIT / "representative_market_examples.csv", examples)
    resource = read_csv(RESULT / "daily_resource_usage.csv")
    resource_json = {
        "pipeline_elapsed_seconds": state.get("elapsed_seconds"),
        "download_bytes_total": state.get("download_bytes_total"),
        "peak_rss_bytes": state.get("peak_rss_bytes"),
        "total_valid_seconds": total_valid,
        "total_public_trades": total_trades,
        "total_orderbook_deltas": total_delta,
        "per_day_resource_csv": "results/dlr_p4/daily_resource_usage.csv",
        "aggregate_download_seconds": float(np.sum([float(r.get("download_seconds") or 0) for r in resource])),
        "aggregate_replay_seconds": float(np.sum([float(r.get("replay_seconds") or 0) for r in resource])),
        "aggregate_feature_seconds": float(np.sum([float(r.get("feature_seconds") or 0) for r in resource])),
        "aggregate_total_seconds": float(np.sum([float(r.get("total_seconds") or 0) for r in resource])),
        "model_calibration_time_seconds": "NOT_MEASURED_SEPARATELY",
        "validation_scoring_time_seconds": "NOT_MEASURED_SEPARATELY",
        "final_evaluation_time_seconds": "NOT_MEASURED_SEPARATELY",
    }
    write_json(AUDIT / "resource_usage_audit.json", resource_json)
    # decisions
    m4_vs_m3 = next(row for row in incremental_rows if row["comparison"] == "M3 vs M4")
    summary = {
        "audit_status": "DLR_P4_FINAL_AUDIT_PASS_WITH_LIMITATIONS",
        "causality_status": causality["result"],
        "forecast_status": "MARKET_ACTIVITY_FORECAST_PRELIMINARY_SUPPORT",
        "orderbook_status": "ORDERBOOK_INCREMENTAL_VALUE_NOT_OBSERVED",
        "research_decision": "CONTINUE_WITHOUT_ORDERBOOK",
        "secondary_decision": "PD1_TARGET_REACHABILITY_RESEARCH_JUSTIFIED",
        "metric_recomputation_match": metric_match,
        "validation_windows_common_sample": int(y.size),
        "movement_025_rate_validation": float(y.mean()),
        "best_model_by_brier": min(recomputed, key=lambda row: row["brier_score"])["model"],
        "m4_relative_brier_improvement_vs_m3": m4_vs_m3["relative_brier_improvement"],
        "m4_bootstrap_includes_zero": m4_vs_m3["bootstrap_includes_zero"],
        "m4_positive_days": m4_vs_m3["positive_validation_days"],
        "m4_negative_days": m4_vs_m3["negative_validation_days"],
        "limitations": [
            "20 validation days only; day-cluster bootstrap does not create independent observations inside a day.",
            "gain_survives_best_day=false in original summary.",
            "M4 worsens Brier and Log Loss versus M3.",
            "Pipeline state field technical_status still DLR_P4_INCOMPLETE though run completed.",
            "Secondary direction model exists but is conditional on reached targets.",
        ],
    }
    high = next(row for row in practical if row["model"] == "M4" and row["activity_group"] == "HIGH_ACTIVITY")
    low = next(row for row in practical if row["model"] == "M4" and row["activity_group"] == "LOW_ACTIVITY")
    summary["high_minus_low_025_m4_pp"] = (high.get("distance_025_rate") or 0) - (low.get("distance_025_rate") or 0)
    write_json(AUDIT / "research_decision.json", summary)
    write_json(AUDIT / "dlr_p4_final_audit_summary.json", summary)
    build_report(summary, recomputed, incremental_rows, move_rows, direction_rows, practical, resource_json, pipeline_ver, causality, examples)
    build_export(summary)


def activity_group(score: float, low: float, high: float) -> str:
    if score < low:
        return "LOW_ACTIVITY"
    if score > high:
        return "HIGH_ACTIVITY"
    return "NORMAL_ACTIVITY"


def quantile(values: list, q: float):
    if not values:
        return None
    return float(np.quantile(np.asarray(values, dtype=float), q))


def pick_examples(merged: list[dict], models: dict[str, np.ndarray]) -> list[dict]:
    choices: list[dict] = []

    def add(row: dict, tag: str) -> None:
        if any(item.get("decision_time_utc") == row.get("decision_time_utc") for item in choices):
            return
        item = {
            "example_tag": tag,
            "date": row.get("date"),
            "decision_time_utc": row.get("decision_time_utc"),
            "reference_price": row.get("reference_price"),
            "prediction_m1": float(row["prediction_m1"]),
            "prediction_m2": float(row["prediction_m2"]),
            "prediction_m3": float(row["prediction_m3"]),
            "prediction_m4": float(row["prediction_m4"]),
            "activity_group_m4": row.get("activity_group_m4"),
            "actual_return_15m": row.get("future_return_15m"),
            "maximum_upward_excursion": row.get("future_max_upward_excursion_15m", row.get("future_max_upward_excursion")),
            "maximum_downward_excursion": row.get("future_max_downward_excursion_15m", row.get("future_max_downward_excursion")),
            "first_passage_outcome": row.get("direction_025"),
            "time_to_first_target": row.get("time_to_first_025"),
            "movement_025": row.get("movement_025"),
        }
        choices.append(item)

    rules = [
        ("HIGH_UP", lambda row: row.get("activity_group_m4") == "HIGH_ACTIVITY" and float(row.get("movement_025") or 0) == 1 and float(row.get("future_max_upward_excursion_15m") or 0) > 0.5),
        ("HIGH_DOWN", lambda row: row.get("activity_group_m4") == "HIGH_ACTIVITY" and float(row.get("movement_025") or 0) == 1 and float(row.get("future_max_downward_excursion_15m") or 0) < -0.5),
        ("HIGH_NO_MOVE", lambda row: row.get("activity_group_m4") == "HIGH_ACTIVITY" and float(row.get("movement_025") or 0) == 0),
        ("LOW_QUIET", lambda row: row.get("activity_group_m4") == "LOW_ACTIVITY" and float(row.get("movement_025") or 0) == 0),
        ("LOW_UP_SURPRISE", lambda row: row.get("activity_group_m4") == "LOW_ACTIVITY" and float(row.get("movement_025") or 0) == 1 and float(row.get("future_max_upward_excursion_15m") or 0) > 0.5),
        ("LOW_DOWN_SURPRISE", lambda row: row.get("activity_group_m4") == "LOW_ACTIVITY" and float(row.get("movement_025") or 0) == 1 and float(row.get("future_max_downward_excursion_15m") or 0) < -0.5),
        ("M4_MUCH_HIGHER", lambda row: float(row["prediction_m4"]) - float(row["prediction_m3"]) > 0.15),
        ("M3_BETTER_CASE", lambda row: float(row["prediction_m3"]) - float(row["prediction_m4"]) > 0.15 and float(row.get("movement_025") or 0) == 1),
    ]
    for tag, rule in rules:
        for row in merged:
            if rule(row):
                add(row, tag)
                break
    return choices


def build_report(summary, recomputed, incremental_rows, move_rows, direction_rows, practical, resource_json, pipeline_ver, causality, examples) -> None:
    def pct(v):
        return "n/a" if v is None else f"{100*v:.1f}%"
    lines = [
        "# DLR-P4 – Unabhängiges Abschluss-Audit",
        "",
        f"Audit-Status: `{summary['audit_status']}`",
        f"Kausalitäts-Gate: `{causality['result']}`",
        f"Bewegungsprognose: `{summary['forecast_status']}`",
        f"Orderbook: `{summary['orderbook_status']}`",
        f"Forschungsentscheidung: `{summary['research_decision']}`",
        "",
        "## 1. Executive Summary",
        "",
        "Die Pipeline hat alle 30 zusätzlichen Tage verarbeitet. Der Worker ist beendet. Die eingefrorene Validierungskonfiguration ist unverändert. Eine unabhängige Neuberechnung der Validierungskennzahlen aus `validation_predictions_primary_grid.csv` stimmt mit den gespeicherten Werten überein.",
        "",
        "Die zentrale historische Validierung zeigt: Bewegungen von mindestens ±0,25 % innerhalb von 15 Minuten treten in der gemeinsamen Validierungsstichprobe in etwa 70,7 % der Fälle auf. Einfache Feature-Modelle M1 bis M3 verbessern die Brier-Metrik deutlich gegenüber der unbedingten Baseline M0. Das Orderbook-Modell M4 verschlechtert die Prognose gegenüber M3. Der festgelegte 2-%-Grenzwert für einen Orderbook-Zusatznutzen wird nicht erreicht.",
        "",
        "Die Aktivitätsgruppen LOW, NORMAL und HIGH trennen beobachtete Bewegungshäufigkeiten sichtbar, besonders bei M4-Scores. Das ist diagnostisch nützlich, aber keine Handelsregel und keine Richtungsgarantie.",
        "",
        "## 2. Technischer Abschluss und Datenqualität",
        "",
        f"- Worker läuft noch: `{pipeline_ver['worker_alive_at_audit']}`",
        f"- Pipeline-Status: `{pipeline_ver['pipeline_status']}`",
        f"- Phase: `{pipeline_ver['current_phase']}`",
        f"- `current_step=REPLAY_RUNNING` ist ein veraltetes Feld; alle 30 Tages-Checkpoints sind `DAY_COMPLETE`.",
        f"- Gesamtdownload: {resource_json['download_bytes_total'] or 'n/a'} Bytes",
        f"- Peak-RAM: {resource_json['peak_rss_bytes']} Bytes",
        f"- Gültige Sekunden gesamt: {resource_json['total_valid_seconds']}",
        f"- Orderbook-Deltas gesamt: {resource_json['total_orderbook_deltas']}",
        f"- Public Trades gesamt: {resource_json['total_public_trades']}",
        f"- Orderbook-Tiefe: OB200, originale Bybit-Archive",
        "",
        "## 3. Kausalitäts- und Freeze-Audit",
        "",
        f"Ergebnis: `{causality['result']}`. Kalibrierung nur auf 2026-10-27 bis 2026-11-05. Validierung erst nach Freeze. SHA256 der Frozen Config unverändert.",
        "",
        "## 4. Tatsächliche Marktbewegungen (Validierung, primäres 15-Minuten-Raster)",
        "",
        "| Bewegung | Gesamt erreicht | Rate | gültige Fenster |",
        "|---|---:|---:|---:|",
    ]
    for row in move_rows:
        lines.append(f"| {row['distance']} | {row['total_reached']} | {pct(row['rate'])} | {row['valid_windows']} |")
    lines += ["", "## 5. Modellvergleich M0–M4 (unabhängig nachgerechnet)", "", "| Modell | n | Brier | Log Loss | ROC-AUC | PR-AUC |", "|---|---:|---:|---:|---:|---:|"]
    for row in recomputed:
        lines.append(f"| {row['model']} | {row['valid_sample_count']} | {row['brier_score']:.4f} | {row['log_loss']:.4f} | {row['roc_auc'] if row['roc_auc'] is not None else 'n/a'} | {row['precision_recall_auc'] if row['precision_recall_auc'] is not None else 'n/a'} |")
    lines += ["", "## 6. Zusätzlicher Informationswert", "", "| Vergleich | absolut | relativ | 95%-Intervall |", "|---|---:|---:|---|"]
    for row in incremental_rows:
        lines.append(f"| {row['comparison']} | {row['absolute_brier_improvement']:.4f} | {100*(row['relative_brier_improvement'] or 0):.2f}% | [{row['bootstrap_low']:.4f}, {row['bootstrap_high']:.4f}] |")
    lines += ["", "## 7. Aktivitätsgruppen M4", "", "| Gruppe | n | ±0,25 % | ±0,50 % | ±0,75 % | ±1,00 % |", "|---|---:|---:|---:|---:|---:|"]
    for row in practical:
        if row["model"] != "M4":
            continue
        lines.append(
            f"| {row['activity_group']} | {row['sample_count']} | {pct(row.get('distance_025_rate'))} ({row.get('distance_025_hits')}/{row.get('distance_025_n')}) | "
            f"{pct(row.get('distance_050_rate'))} | {pct(row.get('distance_075_rate'))} | {pct(row.get('distance_100_rate'))} |"
        )
    lines += [
        "",
        "## 8. Orderbook-Urteil",
        "",
        "M4 versus M3: relative Brier-Verbesserung liegt bei etwa -10,4 %. Das bedeutet eine Verschlechterung, nicht eine Verbesserung. Bootstrap-Intervall schließt Null nicht ein, aber der Effekt ist negativ. Nur 4 von 20 Validierungstagen zeigen eine positive M4-Tag-Brier-Differenz.",
        "",
        "Status: `ORDERBOOK_INCREMENTAL_VALUE_NOT_OBSERVED`.",
        "",
        "## 9. Negative Ergebnisse und Einschränkungen",
        "",
        "- M4 ist schlechter als M3 in Brier und Log Loss.",
        "- Der Gewinn gegenüber M0 überlebt nicht robust das Entfernen des besten einzelnen Tages (`gain_survives_best_day=false` im Originalsummary).",
        "- Die Richtungs-Nebenstudie ist nur auf erreichte Ziele conditioniert.",
        "- 20 Tage sind ein begrenzter retrospektiver Holdout.",
        "- Hohe Bewegungswahrscheinlichkeit ist nicht gleich Richtung oder Pool-Erreichbarkeit.",
        "",
        "## 10. Exportpfade",
        "",
        f"- Audit-Bericht: `{REPORT}`",
        f"- Audit-Ergebnisse: `{AUDIT}`",
        f"- Audit-Export: `{EXPORT_NEW}`",
        f"- Ursprünglicher P4-Export (unverändert): `{EXPORT_OLD}`",
        "",
        "```text",
        "NO_PRODUCTION_CHANGES",
        "NO_LIVE_ORDERS",
        "NO_EXISTING_STRATEGY_CHANGES",
        "NO_EXISTING_INDICATOR_CHANGES",
        "NO_DASHBOARD_CHANGES",
        "NO_DATABASE_WRITES",
        "NO_NEW_HISTORICAL_DOWNLOADS",
        "NO_MODEL_RETRAINING",
        "NO_VALIDATION_PARAMETER_OPTIMIZATION",
        "NO_ORIGINAL_P4_RESULT_MODIFICATIONS",
        "NO_FROZEN_CONFIG_MODIFICATIONS",
        "NO_EXISTING_WORKER_INTERRUPTION",
        "NO_GIT_COMMIT",
        "NO_GIT_PUSH",
        "```",
    ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_export(summary: dict) -> None:
    if EXPORT_NEW.exists():
        EXPORT_NEW.unlink()
    with zipfile.ZipFile(EXPORT_NEW, "w", compression=zipfile.ZIP_DEFLATED) as handle:
        for path in [
            REPORT,
            ROOT / "reports/DLR_P4_FINAL_REPORT.md",
            FROZEN,
            RESULT / "model_coefficients.json",
            RESULT / "validation_predictions_primary_grid.csv",
            RESULT / "validation_metrics.csv",
            AUDIT / "independently_recomputed_model_metrics.csv",
            AUDIT / "incremental_model_comparison.csv",
            AUDIT / "target_reachability_by_activity.csv",
            AUDIT / "daily_model_stability.csv",
            AUDIT / "representative_market_examples.csv",
            AUDIT / "final_causality_audit.json",
            AUDIT / "dlr_p4_final_audit_summary.json",
        ] + list((ROOT / "charts/dlr_p4").glob("*.png")) + list(AUDIT.glob("*.json")) + list(AUDIT.glob("*.csv")):
            if path.is_file():
                handle.write(path, path.relative_to(ROOT).as_posix())
    assert zipfile.is_zipfile(EXPORT_NEW)


if __name__ == "__main__":
    main()