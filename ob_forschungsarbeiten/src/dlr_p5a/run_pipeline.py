"""DLR-P5A detached worker — candle vs mid M1 equivalence."""

from __future__ import annotations

import csv
import fcntl
import gc
import json
import os
import signal
import sys
import threading
import time
import traceback
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "backtester" / "short" / "dashboard"))

from src.dlr_p4.io_util import (
    atomic_write_json,
    atomic_write_text,
    dumps,
    read_json,
    rss_bytes,
    sha256_bytes,
    sha256_file,
    write_table,
)
from src.dlr_p4.models import (
    activity_group,
    apply_frozen,
    day_cluster_bootstrap,
    fit_logistic,
    leave_one_day,
    metric_block,
    paired_bootstrap,
    predict,
    prepare,
    thresholds,
)
from src.dlr_p4.outcomes import primary_grid
from src.dlr_p5a.candles import audit_range, coverage_query, load_or_fetch
from src.dlr_p5a.charts import chart_brier, chart_confusion, chart_daily, chart_feature_scatter, chart_scores
from src.dlr_p5a.features import feature_row, mid_to_candle_name
from src.dlr_p5a.outcomes_candle import movement_touch
from src.dlr_p5a.verify import reproduce_m1

CONFIG_PATH = ROOT / "configs" / "dlr_p5a_research_config.json"
FROZEN_P5A = ROOT / "configs" / "dlr_p5a_frozen_config.json"
P4_FROZEN = ROOT / "configs" / "dlr_p4_frozen_validation_config.json"
STATE_PATH = ROOT / "state" / "dlr_p5a" / "pipeline_state.json"
LOCK_PATH = ROOT / "state" / "dlr_p5a" / "pipeline.lock"
PID_PATH = ROOT / "state" / "dlr_p5a" / "pipeline.pid"
RESULT_DIR = ROOT / "results" / "dlr_p5a"
CHART_DIR = ROOT / "charts" / "dlr_p5a"
CACHE_DIR = RESULT_DIR / "candle_cache"
REPORT_PATH = ROOT / "reports" / "DLR_P5A_FINAL_REPORT.md"
EXPORT_PATH = ROOT / "audits" / "DLR_P5A_RESEARCH_EXPORT.zip"

LOCK = threading.RLock()
STOP = threading.Event()
STATE: dict = {}
CONFIG: dict = {}
P4_FROZEN_DATA: dict = {}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def save_state() -> None:
    with LOCK:
        STATE["updated_at_utc"] = utc_now()
        atomic_write_json(STATE_PATH, STATE)


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def day_epoch(day: str, t: int) -> int:
    base = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return int(base.timestamp()) + int(t)


def load_p4_tables() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    p4 = ROOT / CONFIG["p4_results_dir"]
    cal_f = pd.read_parquet(p4 / "calibration_features.parquet")
    cal_l = pd.read_parquet(p4 / "calibration_labels.parquet")
    val_f = pd.read_parquet(p4 / "validation_features.parquet")
    val_l = pd.read_parquet(p4 / "validation_labels.parquet")
    for frame in (cal_f, val_f):
        frame["primary"] = frame["t"].astype(int).map(primary_grid)
    cal_f = cal_f[cal_f["primary"]].copy()
    val_f = val_f[val_f["primary"]].copy()
    cal_l = cal_l.merge(cal_f[["date", "t"]], on=["date", "t"])
    val_l = val_l.merge(val_f[["date", "t"]], on=["date", "t"])
    return cal_f, cal_l, val_f, val_l


def build_candle_features(cal_f: pd.DataFrame, val_f: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    symbol = CONFIG["symbol"]
    exchange = CONFIG["exchange"]
    rows_cal = []
    rows_val = []
    for role, frame, bucket in (("calibration", cal_f, rows_cal), ("validation", val_f, rows_val)):
        for day in sorted(frame["date"].unique()):
            bars = load_or_fetch(CACHE_DIR, symbol, day, exchange)
            for t in frame.loc[frame["date"] == day, "t"].astype(int):
                row = feature_row(bars, int(t))
                row["date"] = day
                row["role"] = role
                bucket.append(row)
            gc.collect()
    return pd.DataFrame(rows_cal), pd.DataFrame(rows_val)


def feature_comparison(cal_f: pd.DataFrame, cal_c: pd.DataFrame, val_f: pd.DataFrame, val_c: pd.DataFrame) -> tuple[list[dict], dict]:
    pairs = [
        ("previous_price_range_5m", "candle_price_range_5m"),
        ("previous_price_range_15m", "candle_price_range_15m"),
        ("realized_volatility_5m", "candle_realized_volatility_5m"),
        ("realized_volatility_15m", "candle_realized_volatility_15m"),
        ("absolute_price_return_5m", "candle_absolute_return_5m"),
        ("absolute_price_return_15m", "candle_absolute_return_15m"),
    ]
    merged = pd.concat(
        [
            cal_f.merge(cal_c, on=["date", "t", "role"]),
            val_f.merge(val_c, on=["date", "t", "role"]),
        ],
        ignore_index=True,
    )
    summary = {}
    for mid_name, candle_name in pairs:
        o = merged[mid_name].to_numpy(dtype=float)
        c = merged[candle_name].to_numpy(dtype=float)
        mask = np.isfinite(o) & np.isfinite(c) & (o != 0)
        if mask.sum() < 3:
            summary[mid_name] = {"n": int(mask.sum())}
            continue
        diff = c[mask] - o[mask]
        rel = diff / np.abs(o[mask])
        summary[mid_name] = {
            "n": int(mask.sum()),
            "pearson": float(stats.pearsonr(o[mask], c[mask])[0]),
            "spearman": float(stats.spearmanr(o[mask], c[mask])[0]),
            "median_abs_diff": float(np.median(np.abs(diff))),
            "mean_abs_diff": float(np.mean(np.abs(diff))),
            "median_rel_diff": float(np.median(np.abs(rel))),
            "mean_signed_diff": float(np.mean(diff)),
        }
    scatter = []
    for mid_name, candle_name in pairs:
        chunk = merged[["date", "t", mid_name, candle_name]].dropna()
        chunk = chunk[chunk[mid_name] != 0]
        for _, row in chunk.iloc[:: max(1, len(chunk) // 80)].iterrows():
            scatter.append(
                {
                    "feature": mid_name,
                    "date": row["date"],
                    "t": int(row["t"]),
                    "original": float(row[mid_name]),
                    "candle": float(row[candle_name]),
                }
            )
    write_csv(RESULT_DIR / "feature_comparison_scatter.csv", scatter)
    atomic_write_json(RESULT_DIR / "feature_comparison_summary.json", summary)
    return scatter, summary


def _fit_single(rows: list[dict], column: str, labels_key: str) -> dict:
    pack = prepare(rows, [column], CONFIG["model"].get("log1p", []), target_key=labels_key)
    fitted = fit_logistic(pack["x"], pack["y"], {"model": CONFIG["model"]})
    return {
        "columns": [column],
        "kept": [column],
        "dropped": [],
        "intercept": fitted["intercept"],
        "coef": fitted["coef"],
        "mean": {column: pack["mean"][column]},
        "std": {column: pack["std"][column]},
    }


def freeze_models(
    cal_rows: list[dict],
    direct_ok: bool,
    direct_meta: dict,
) -> dict:
    candle_cols = CONFIG["candle_features"]["names"]
    pack = prepare(cal_rows, candle_cols, [], target_key=CONFIG["model"]["primary_label"])
    fitted = fit_logistic(pack["x"], pack["y"], {"model": CONFIG["model"]})
    m1_candle = {
        "columns": candle_cols,
        "kept": pack["kept"],
        "dropped": pack["dropped"],
        "intercept": fitted["intercept"],
        "coef": fitted["coef"],
        "mean": pack["mean"],
        "std": pack["std"],
    }
    scores_cal = predict(pack["x"], m1_candle)
    activity = {"M1-CANDLE-CALIBRATED": thresholds(100.0 * scores_cal)}
    models = {
        "M1-CANDLE-CALIBRATED": m1_candle,
        "M1-SIMPLE-RV5": _fit_single(cal_rows, "candle_realized_volatility_5m", CONFIG["model"]["primary_label"]),
        "M1-SIMPLE-RV15": _fit_single(cal_rows, "candle_realized_volatility_15m", CONFIG["model"]["primary_label"]),
        "M1-SIMPLE-RANGE15": _fit_single(cal_rows, "candle_price_range_15m", CONFIG["model"]["primary_label"]),
    }
    if direct_ok:
        models["M1-CANDLE-DIRECT"] = {
            "status": "APPLIED",
            "source": "P4 frozen M1 with candle values mapped into mid feature names",
            "note": direct_meta,
        }
    else:
        models["M1-CANDLE-DIRECT"] = {"status": "DIRECT_TRANSFER_NOT_COMPARABLE", "note": direct_meta}
    frozen = {
        "phase": "DLR-P5A",
        "created_at_utc": utc_now(),
        "calibration_days": CONFIG["calibration_days"],
        "comparison_days": CONFIG["comparison_days"],
        "clock": CONFIG["clock"],
        "models": models,
        "activity_thresholds": activity,
        "m0_probability": P4_FROZEN_DATA["models"]["M0"]["probability"],
        "m0_rolling_24h": CONFIG["m0_rolling_24h"],
        "pilot_tolerance": CONFIG["pilot_tolerance"],
        "feature_definitions": read_json(RESULT_DIR / "m1_verify_audit.json")["feature_definitions"],
    }
    text = dumps(frozen)
    frozen["config_sha256"] = sha256_bytes(text.encode("utf-8"))
    atomic_write_json(FROZEN_P5A, frozen)
    return frozen


def direct_transfer_ok(summary: dict) -> tuple[bool, dict]:
    rule = CONFIG["direct_transfer"]
    checks = []
    ok = True
    for name, block in summary.items():
        if "pearson" not in block:
            ok = False
            checks.append({"feature": name, "reason": "insufficient overlap"})
            continue
        local = block["pearson"] >= rule["min_pearson_per_feature"] and block["median_rel_diff"] <= rule["median_relative_diff_max"]
        checks.append(
            {
                "feature": name,
                "pearson": block["pearson"],
                "median_rel_diff": block["median_rel_diff"],
                "pass": local,
            }
        )
        ok = ok and local
    return ok, {"checks": checks, "comparable": ok}


def merge_rows(features: pd.DataFrame, labels: pd.DataFrame, candle: pd.DataFrame) -> list[dict]:
    merged = features.merge(labels, on=["date", "t"], suffixes=("", "_lbl")).merge(
        candle.drop(columns=["role"], errors="ignore"), on=["date", "t"]
    )
    return merged.to_dict("records")


def predict_rows(rows: list[dict], model_key: str, frozen: dict) -> np.ndarray:
    out = np.full(len(rows), np.nan)
    if model_key == "M0":
        return np.full(len(rows), float(frozen["m0_probability"]))
    if model_key == "M1-MID":
        preds = pd.read_csv(ROOT / CONFIG["p4_results_dir"] / "validation_predictions_primary_grid.csv")
        preds = preds.sort_values("decision_time_utc").reset_index(drop=True)
        vals = preds["prediction_m1"].to_numpy()
        ordered = sorted(rows, key=lambda row: (row["date"], int(row["t"])))
        if len(vals) != len(ordered):
            raise RuntimeError("M1-MID prediction length mismatch")
        pred_map = {(row["date"], int(row["t"])): float(vals[i]) for i, row in enumerate(ordered)}
        return np.asarray([pred_map[(row["date"], int(row["t"]))] for row in rows])
    if model_key == "M1-CANDLE-DIRECT":
        block = frozen["models"]["M1-CANDLE-DIRECT"]
        if block.get("status") == "DIRECT_TRANSFER_NOT_COMPARABLE":
            return out
        mapped = []
        for row in rows:
            item = dict(row)
            for mid_col in P4_FROZEN_DATA["feature_order"]["M1"]:
                item[mid_col] = row.get(mid_to_candle_name(mid_col))
            mapped.append(item)
        pack = apply_frozen(mapped, P4_FROZEN_DATA["models"]["M1"], P4_FROZEN_DATA.get("log1p", []))
        pred = predict(pack["x"], P4_FROZEN_DATA["models"]["M1"])
        out[pack["index"]] = pred
        return out
    block = frozen["models"][model_key]
    columns = block["columns"]
    pack = apply_frozen(rows, block, [])
    pred = predict(pack["x"], block)
    out[pack["index"]] = pred
    return out


def rolling_24h(rows: list[dict], all_rows: list[dict]) -> np.ndarray:
    cfg = CONFIG["m0_rolling_24h"]
    timeline = []
    for row in all_rows:
        ep = day_epoch(row["date"], int(row["t"]))
        label = row.get("movement_025")
        if label is None or not np.isfinite(label):
            continue
        known = ep + CONFIG["clock"]["primary_delay_s"] + CONFIG["clock"]["primary_horizon_s"]
        timeline.append((known, float(label)))
    timeline.sort(key=lambda item: item[0])
    out = np.full(len(rows), np.nan)
    for i, row in enumerate(rows):
        cur = day_epoch(row["date"], int(row["t"]))
        window = [y for known, y in timeline if cur - cfg["window_s"] <= known < cur]
        if len(window) >= cfg["min_outcomes"]:
            out[i] = float(np.mean(window))
        else:
            out[i] = float(cfg["fallback_probability"])
    return out


def evaluate(rows: list[dict], frozen: dict, all_rows: list[dict]) -> dict:
    y = np.asarray([float(row["movement_025"]) for row in rows])
    days = np.asarray([row["date"] for row in rows])
    models = [
        "M0",
        "M0-ROLLING-24H",
        "M1-MID",
        "M1-CANDLE-DIRECT",
        "M1-CANDLE-CALIBRATED",
        "M1-SIMPLE-RV5",
        "M1-SIMPLE-RV15",
        "M1-SIMPLE-RANGE15",
    ]
    probs = {}
    metrics = []
    mask_common = np.isfinite(y)
    for name in models:
        if name == "M0-ROLLING-24H":
            p = rolling_24h(rows, all_rows)
        else:
            p = predict_rows(rows, name, frozen)
        probs[name] = p
        valid = mask_common & np.isfinite(p)
        m = metric_block(y[valid], p[valid])
        m["model"] = name
        metrics.append(m)
    required = [
        "M0",
        "M0-ROLLING-24H",
        "M1-MID",
        "M1-CANDLE-CALIBRATED",
        "M1-SIMPLE-RV5",
        "M1-SIMPLE-RV15",
        "M1-SIMPLE-RANGE15",
    ]
    if frozen["models"]["M1-CANDLE-DIRECT"].get("status") != "DIRECT_TRANSFER_NOT_COMPARABLE":
        required.append("M1-CANDLE-DIRECT")
    common = mask_common.copy()
    for name in required:
        common &= np.isfinite(probs[name])
    y_c = y[common]
    day_c = days[common]
    for row in metrics:
        name = row["model"]
        valid = common & np.isfinite(probs[name])
        m = metric_block(y[valid], probs[name][valid])
        row["common_sample_count"] = int(valid.sum())
        row.update(m)
    write_csv(RESULT_DIR / "validation_metrics.csv", metrics)
    mid_block = metric_block(y_c, probs["M1-MID"][common])
    cal_block = metric_block(y_c, probs["M1-CANDLE-CALIBRATED"][common])
    mid_brier = mid_block.get("brier_score")
    cal_brier = cal_block.get("brier_score")
    rel = None if not mid_brier else (cal_brier - mid_brier) / mid_brier
    boot = day_cluster_bootstrap(
        y_c,
        probs["M1-MID"][common],
        probs["M1-CANDLE-CALIBRATED"][common],
        day_c,
        CONFIG["uncertainty"]["iterations"],
        CONFIG["uncertainty"]["seed"],
    )
    versus = paired_bootstrap(
        y_c,
        probs["M1-MID"][common],
        probs["M1-CANDLE-CALIBRATED"][common],
        day_c,
        CONFIG["uncertainty"]["iterations"],
        CONFIG["uncertainty"]["seed"],
    )
    daily = []
    for day in np.unique(day_c):
        hold = day_c == day
        daily.append(
            {
                "day": str(day),
                "brier_m1_mid": metric_block(y_c[hold], probs["M1-MID"][common][hold])["brier_score"],
                "brier_m1_candle_cal": metric_block(y_c[hold], probs["M1-CANDLE-CALIBRATED"][common][hold])["brier_score"],
            }
        )
    write_csv(RESULT_DIR / "daily_metrics.csv", daily)
    pilot = {
        "relative_brier_worsening": rel,
        "within_5_percent_tolerance": rel is not None and rel <= CONFIG["pilot_tolerance"]["max_relative_brier_worsening_vs_m1_mid"],
        "bootstrap_day_cluster": boot,
        "paired_bootstrap": versus,
    }
    atomic_write_json(RESULT_DIR / "pilot_tolerance_check.json", pilot)
    return {"metrics": metrics, "probs": probs, "common_n": int(common.sum()), "daily": daily, "y": y_c, "days": day_c}


def activity_states(rows: list[dict], probs_mid: np.ndarray, probs_candle: np.ndarray, frozen: dict) -> dict:
    mid_thr = P4_FROZEN_DATA["activity_thresholds"]["M1"]
    cal_thr = frozen["activity_thresholds"]["M1-CANDLE-CALIBRATED"]
    groups_mid = [
        activity_group(100.0 * s, mid_thr["p33"], mid_thr["p67"]) if np.isfinite(s) else None for s in probs_mid
    ]
    groups_candle = [
        activity_group(100.0 * s, cal_thr["p33"], cal_thr["p67"]) if np.isfinite(s) else None for s in probs_candle
    ]
    labels = ["LOW_ACTIVITY", "NORMAL_ACTIVITY", "HIGH_ACTIVITY"]
    matrix = np.zeros((3, 3), dtype=int)
    for a, b in zip(groups_mid, groups_candle):
        if a in labels and b in labels:
            matrix[labels.index(a), labels.index(b)] += 1
    agreement = float(np.trace(matrix) / matrix.sum()) if matrix.sum() else 0.0
    flip_lh = int(matrix[0, 2] + matrix[2, 0])
    return {"confusion": matrix.tolist(), "agreement": agreement, "direct_low_high_flips": flip_lh}


def outcome_secondary(val_rows: list[dict]) -> list[dict]:
    symbol = CONFIG["symbol"]
    exchange = CONFIG["exchange"]
    distances = CONFIG["outcome_secondary"]["distances"]
    rows = []
    for day in sorted({row["date"] for row in val_rows}):
        bars = load_or_fetch(CACHE_DIR, symbol, day, exchange)
        for row in val_rows:
            if row["date"] != day:
                continue
            t = int(row["t"])
            item = {"date": day, "t": t, "movement_025_mid": row.get("movement_025")}
            for key, dist in distances.items():
                mid = item["movement_025_mid"] if key == "025" else row.get(f"movement_{key}")
                candle = movement_touch(
                    bars,
                    t,
                    CONFIG["outcome_secondary"]["delay_s"],
                    CONFIG["outcome_secondary"]["horizon_s"],
                    dist,
                )
                item[f"candle_{key}"] = candle["movement"]
                item[f"candle_direction_{key}"] = candle["direction"]
            rows.append(item)
    write_csv(RESULT_DIR / "outcome_mid_vs_candle.csv", rows)
    return rows


def write_report(audit: dict, metrics: list[dict], pilot: dict, activity: dict, coverage: dict) -> None:
    mid = next(m for m in metrics if m["model"] == "M1-MID")
    cal = next(m for m in metrics if m["model"] == "M1-CANDLE-CALIBRATED")
    tol = pilot.get("within_5_percent_tolerance")
    if audit.get("reproduction_pass"):
        status = "DLR_P5A_CANDLE_COMPARISON_COMPLETE" if tol else "DLR_P5A_CANDLE_COMPARISON_COMPLETE_WITH_LIMITATIONS"
    else:
        status = "DLR_P5A_ORIGINAL_M1_REPRODUCTION_FAILED"
    comparability = (
        "CANDLE_MODEL_COMPARABLE_PRELIMINARY_SUPPORT"
        if tol and not pilot.get("bootstrap_day_cluster", {}).get("includes_zero", True)
        else "CANDLE_MODEL_COMPARABILITY_UNCERTAIN"
        if tol
        else "CANDLE_MODEL_MATERIALLY_WORSE"
    )
    lines = [
        "# DLR-P5A Final Report",
        "",
        f"Status: `{status}`",
        f"Candle comparability (pilot): `{comparability}`",
        "",
        "## A–S (measured)",
        "",
        f"- M1 reproduction max abs diff: {audit.get('reproduction_max_abs_diff')}",
        f"- Candle table coverage: {coverage}",
        f"- M1-MID Brier: {mid.get('brier_score')}",
        f"- M1-CANDLE-CALIBRATED Brier: {cal.get('brier_score')}",
        f"- Relative Brier change: {pilot.get('relative_brier_worsening')}",
        f"- Activity agreement MID vs Candle: {activity.get('agreement')}",
        "",
        "## Safety",
        "",
        "```",
        "NO_PRODUCTION_CHANGES",
        "NO_DASHBOARD_CHANGES",
        "NO_LIVE_ORDERS",
        "NO_DATABASE_WRITES",
        "NO_NEW_HISTORICAL_DOWNLOADS",
        "NO_GIT_COMMIT",
        "NO_GIT_PUSH",
        "```",
    ]
    atomic_write_text(REPORT_PATH, "\n".join(lines) + "\n")
    atomic_write_json(
        RESULT_DIR / "dlr_p5a_summary.json",
        {
            "technical_status": status,
            "candle_comparability": comparability,
            "m1_reproduction_pass": audit.get("reproduction_pass"),
            "pilot_tolerance": pilot,
        },
    )


def write_export() -> None:
    EXPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(EXPORT_PATH, "w", compression=zipfile.ZIP_DEFLATED) as handle:
        for pattern in (
            "src/dlr_p5a/*.py",
            "tests/dlr_p5a/*.py",
            "configs/dlr_p5a*.json",
            "results/dlr_p5a/*",
            "charts/dlr_p5a/*.png",
            "reports/DLR_P5A_FINAL_REPORT.md",
        ):
            for path in ROOT.glob(pattern):
                if path.is_file():
                    handle.write(path, path.relative_to(ROOT).as_posix())


def step_verify() -> dict:
    return reproduce_m1(ROOT / CONFIG["p4_results_dir"], P4_FROZEN, RESULT_DIR / "m1_verify_audit.json")


def run() -> None:
    global P4_FROZEN_DATA
    P4_FROZEN_DATA = read_json(P4_FROZEN)
    STATE["current_step"] = "VERIFY_M1"
    save_state()
    audit = step_verify()
    if not audit.get("reproduction_pass"):
        STATE["technical_status"] = "DLR_P5A_ORIGINAL_M1_REPRODUCTION_FAILED"
        save_state()
        write_report(audit, [], {}, {}, {})
        return

    STATE["current_step"] = "CANDLE_AUDIT"
    save_state()
    days = CONFIG["calibration_days"] + CONFIG["comparison_days"]
    audit_cov = coverage_query(CONFIG["symbol"])
    atomic_write_json(RESULT_DIR / "candle_coverage.json", audit_cov)
    candle_audit = audit_range(days, CONFIG["symbol"], CACHE_DIR, CONFIG["exchange"], RESULT_DIR / "candle_day_audit.json")
    if candle_audit["data_quality_blocked"]:
        STATE["technical_status"] = "DLR_P5A_DATA_QUALITY_BLOCKED"
        save_state()
        return

    STATE["current_step"] = "FEATURES"
    save_state()
    cal_f, cal_l, val_f, val_l = load_p4_tables()
    cal_c, val_c = build_candle_features(cal_f, val_f)
    write_table(RESULT_DIR / "calibration_candle_features.parquet", cal_c.to_dict("records"))
    write_table(RESULT_DIR / "validation_candle_features.parquet", val_c.to_dict("records"))
    scatter, summary = feature_comparison(cal_f, cal_c, val_f, val_c)
    direct_ok, direct_meta = direct_transfer_ok(summary)

    STATE["current_step"] = "FREEZE"
    save_state()
    cal_rows = merge_rows(cal_f, cal_l, cal_c)
    val_rows = merge_rows(val_f, val_l, val_c)
    frozen = freeze_models(cal_rows, direct_ok, direct_meta)

    STATE["current_step"] = "EVALUATE"
    save_state()
    eval_pack = evaluate(val_rows, frozen, cal_rows + val_rows)
    probs_mid = eval_pack["probs"]["M1-MID"]
    probs_cal = eval_pack["probs"]["M1-CANDLE-CALIBRATED"]
    activity = activity_states(val_rows, probs_mid, probs_cal, frozen)
    atomic_write_json(RESULT_DIR / "activity_state_agreement.json", activity)
    outcome_secondary(val_rows)

    STATE["current_step"] = "CHARTS"
    save_state()
    chart_feature_scatter(scatter, CHART_DIR / "01_feature_scatter.png")
    chart_brier(eval_pack["metrics"], CHART_DIR / "02_brier_comparison.png")
    sample_times = [f"{row['date'][5:]} {int(row['t']) // 3600:02d}:{(int(row['t']) % 3600) // 60:02d}" for row in val_rows[:120]]
    chart_scores(
        sample_times,
        {
            "M1-MID": eval_pack["probs"]["M1-MID"][:120].tolist(),
            "M1-CANDLE-CAL": eval_pack["probs"]["M1-CANDLE-CALIBRATED"][:120].tolist(),
            "M1-SIMPLE-RV15": eval_pack["probs"]["M1-SIMPLE-RV15"][:120].tolist(),
        },
        CHART_DIR / "03_market_activity_scores.png",
    )
    chart_brier(
        [
            {"model": "M1-MID", "brier_score": next(m["brier_score"] for m in eval_pack["metrics"] if m["model"] == "M1-MID")},
            {"model": "M1-CANDLE-CAL", "brier_score": next(m["brier_score"] for m in eval_pack["metrics"] if m["model"] == "M1-CANDLE-CALIBRATED")},
            {"model": "M1-SIMPLE-RV15", "brier_score": next(m["brier_score"] for m in eval_pack["metrics"] if m["model"] == "M1-SIMPLE-RV15")},
        ],
        CHART_DIR / "04_activity_group_preview.png",
    )
    chart_daily(eval_pack["daily"], CHART_DIR / "05_daily_stability.png")
    chart_confusion(np.asarray(activity["confusion"]), CHART_DIR / "06_activity_confusion.png")
    chart_feature_scatter(scatter[:200], CHART_DIR / "07_example_candlestick_panel.png")

    pilot = read_json(RESULT_DIR / "pilot_tolerance_check.json")
    write_report(audit, eval_pack["metrics"], pilot, activity, audit_cov)
    write_export()
    STATE["technical_status"] = read_json(RESULT_DIR / "dlr_p5a_summary.json")["technical_status"]
    STATE["current_step"] = "COMPLETE"
    STATE["pipeline_status"] = "COMPLETE"
    STATE.pop("error", None)
    save_state()


def heartbeat() -> None:
    while not STOP.wait(30):
        save_state()


def main() -> None:
    global CONFIG, STATE
    CONFIG = read_json(CONFIG_PATH)
    for path in (RESULT_DIR, CHART_DIR, CACHE_DIR, STATE_PATH.parent):
        path.mkdir(parents=True, exist_ok=True)
    if STATE_PATH.exists():
        STATE = read_json(STATE_PATH)
    else:
        STATE = {"started_at_utc": utc_now(), "pipeline_status": "RUNNING"}
    save_state()
    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()

    def handle_stop(_signum, _frame):
        STOP.set()

    signal.signal(signal.SIGTERM, handle_stop)
    signal.signal(signal.SIGINT, handle_stop)
    started = time.time()
    try:
        force = os.environ.get("DLR_P5A_FORCE") == "1"
        if force or STATE.get("pipeline_status") != "COMPLETE":
            run()
    except Exception:
        STATE["technical_status"] = "DLR_P5A_INCOMPLETE"
        STATE["error"] = traceback.format_exc()
        save_state()
        raise
    finally:
        STOP.set()
        STATE["elapsed_s"] = round(time.time() - started, 1)
        STATE["peak_rss_bytes"] = rss_bytes()
        save_state()


if __name__ == "__main__":
    lock_fd = int(os.environ.get("DLR_P5A_LOCK_FD", "0"))
    if lock_fd:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
    main()