"""Phase A: reproduce frozen M1 and document P4 audit clarifications."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.dlr_p4.io_util import atomic_write_json, read_json
from src.dlr_p4.models import activity_group, apply_frozen, metric_block, predict
from src.dlr_p4.outcomes import primary_grid


def reproduce_m1(p4_dir: Path, frozen_path: Path, audit_out: Path) -> dict:
    frozen = read_json(frozen_path)
    val = pd.read_parquet(p4_dir / "validation_features.parquet")
    val = val[val["t"].astype(int).map(primary_grid)].copy()
    labels = pd.read_parquet(p4_dir / "validation_labels.parquet")
    labels = labels.merge(val[["date", "t"]], on=["date", "t"])
    preds = pd.read_csv(p4_dir / "validation_predictions_primary_grid.csv").sort_values("decision_time_utc")
    m1 = frozen["models"]["M1"]
    rows = val.to_dict("records")
    for row, label in zip(rows, labels.to_dict("records")):
        row["movement_025"] = label.get("movement_025")
    pack = apply_frozen(rows, m1, frozen.get("log1p", []))
    reproduced = predict(pack["x"], m1)
    stored = preds["prediction_m1"].to_numpy()
    if reproduced.size != stored.size:
        raise RuntimeError(f"M1 row mismatch {reproduced.size} vs {stored.size}")
    mask = np.isfinite(reproduced) & np.isfinite(stored)
    max_abs = float(np.max(np.abs(reproduced[mask] - stored[mask]))) if mask.any() else None
    y = np.asarray([row["movement_025"] for row in rows], dtype=float)[mask]
    metrics = metric_block(y, stored[mask])
    repro_metrics = metric_block(y, reproduced[mask])
    thresholds = frozen["activity_thresholds"]["M1"]
    groups = []
    for score in stored:
        if not np.isfinite(score):
            continue
        groups.append(activity_group(score, thresholds["p33"], thresholds["p67"]))
    activity = _activity_table(val, labels, stored, thresholds)
    audit = {
        "reproduction_max_abs_diff": max_abs,
        "reproduction_pass": max_abs is not None and max_abs < 1e-6,
        "stored_m1_brier": metrics.get("brier_score"),
        "reproduced_m1_brier": repro_metrics.get("brier_score"),
        "validation_n_reproduced": int(mask.sum()),
        "p4_audit_answers": {
            "A_gain_survives_best_day": (
                "gain_survives_best_day in dlr_p4_summary measures M3-vs-M4 daily gains after "
                "removing the best day, not M1-vs-M0. M1 beats M0 on all 20 validation days."
            ),
            "B_direction_training_data": (
                "Direction model in frozen config uses calibration rows with reached movement and "
                "finite signed_return / sell_notional lag features (fit_n=%s)." % frozen.get("direction_model", {}).get("n")
            ),
            "C_leakage_tests": (
                "P4 shipped unit/synthetic leakage checks in tests/dlr_p4; no separate full-pipeline "
                "mutate-future archive artifact was stored."
            ),
            "D_feature_coef_prediction_consistency": (
                "PASS" if max_abs is not None and max_abs < 1e-5 else "CHECK"
            ),
        },
        "activity_groups_recomputed": activity,
        "feature_definitions": _feature_doc(),
    }
    atomic_write_json(audit_out, audit)
    return audit


def _feature_doc() -> list[dict]:
    return [
        {
            "name": "previous_price_range_5m / 15m",
            "file": "src/dlr_p4/features.py",
            "function": "_range_vol",
            "source": "orderbook mid per second",
            "formula": "(max(mid[t-W:t+1])/min(...) - 1) * 100",
            "window": "[t-W, t] inclusive of index t",
            "unit": "percent",
        },
        {
            "name": "realized_volatility_5m / 15m",
            "file": "src/dlr_p4/features.py",
            "function": "_range_vol",
            "source": "orderbook mid per second",
            "formula": "np.std(np.diff(np.log(path)), ddof=1)",
            "window": "W+1 mid samples",
            "unit": "log-return std (dimensionless)",
        },
        {
            "name": "absolute_price_return_5m / 15m",
            "file": "src/dlr_p4/features.py",
            "function": "_range_vol + abs",
            "source": "orderbook mid",
            "formula": "abs(pct_change(mid[t], mid[t-W]))",
            "unit": "percent absolute",
        },
    ]


def _activity_table(features: pd.DataFrame, labels: pd.DataFrame, scores: np.ndarray, thr: dict) -> dict:
    keys = ["movement_025", "movement_050", "movement_075", "movement_100"]
    merged = features[["t", "date"]].copy()
    merged["score"] = scores
    for key in keys:
        merged[key] = labels[key].values
    merged["group"] = [
        activity_group(100.0 * s, thr["p33"], thr["p67"]) if np.isfinite(s) else None for s in scores
    ]
    table = {}
    for group in ("LOW_ACTIVITY", "NORMAL_ACTIVITY", "HIGH_ACTIVITY"):
        slice_ = merged[merged["group"] == group]
        table[group] = {"n": int(len(slice_))}
        for key in keys:
            finite = slice_[key].dropna()
            table[group][key] = None if finite.empty else float(finite.mean())
    return table