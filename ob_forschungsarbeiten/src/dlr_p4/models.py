"""Frozen logistic models. Validation rows never enter the fit or the scales."""

from __future__ import annotations

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score


def model_features(config: dict, name: str) -> list[str]:
    block = config["features"]
    columns = list(block["M1"])
    if name in ("M2", "M3", "M4"):
        columns += list(block["M2_extra"])
    if name in ("M3", "M4"):
        columns += list(block["M3_extra"])
    if name == "M4":
        columns += list(block["M4_extra"])
    return columns


def _matrix(rows: list[dict], columns: list[str], log1p: set[str]) -> np.ndarray:
    out = np.empty((len(rows), len(columns)), dtype=float)
    for i, row in enumerate(rows):
        for j, name in enumerate(columns):
            value = row.get(name)
            if value is None or not np.isfinite(value):
                out[i, j] = np.nan
                continue
            out[i, j] = np.log1p(value) if name in log1p and value >= 0 else float(value)
    return out


def valid_mask(matrix: np.ndarray, target: np.ndarray) -> np.ndarray:
    return np.isfinite(matrix).all(axis=1) & np.isfinite(target)


def fit_scales(matrix: np.ndarray) -> tuple[np.ndarray, np.ndarray, list[int]]:
    mean = np.nanmean(matrix, axis=0)
    std = np.nanstd(matrix, axis=0, ddof=1)
    keep = [i for i, value in enumerate(std) if np.isfinite(value) and value >= 1e-12]
    return mean, std, keep


def transform(matrix: np.ndarray, mean: np.ndarray, std: np.ndarray, keep: list[int]) -> np.ndarray:
    scaled = (matrix[:, keep] - mean[keep]) / std[keep]
    return scaled


def fit_logistic(x: np.ndarray, y: np.ndarray, config: dict) -> dict:
    model = config["model"]
    if len(set(y.tolist())) < 2 or min(np.sum(y == 0), np.sum(y == 1)) < model["minimum_class_count"]:
        raise RuntimeError("calibration does not have both outcome classes")
    estimator = LogisticRegression(
        C=model["C"],
        penalty=model["penalty"],
        solver=model["solver"],
        max_iter=model["max_iter"],
        random_state=model["random_state"],
    )
    estimator.fit(x, y)
    return {
        "intercept": float(estimator.intercept_[0]),
        "coef": [float(value) for value in estimator.coef_[0]],
    }


def predict(x: np.ndarray, fitted: dict) -> np.ndarray:
    score = fitted["intercept"] + x @ np.asarray(fitted["coef"], dtype=float)
    return 1.0 / (1.0 + np.exp(-np.clip(score, -50, 50)))


def prepare(rows: list[dict], columns: list[str], log1p: list[str], target_key: str = "movement_025") -> dict:
    matrix = _matrix(rows, columns, set(log1p))
    target = np.asarray([np.nan if row.get(target_key) is None else float(row[target_key]) for row in rows])
    mask = valid_mask(matrix, target)
    mean, std, keep = fit_scales(matrix[mask])
    return {
        "columns": columns,
        "kept": [columns[i] for i in keep],
        "dropped": [columns[i] for i in range(len(columns)) if i not in keep],
        "mean": {columns[i]: float(mean[i]) for i in keep},
        "std": {columns[i]: float(std[i]) for i in keep},
        "x": transform(matrix[mask], mean, std, keep),
        "y": target[mask],
        "index": np.where(mask)[0],
    }


def apply_frozen(rows: list[dict], frozen_model: dict, log1p: list[str], target_key: str = "movement_025") -> dict:
    columns = frozen_model["columns"]
    kept = frozen_model["kept"]
    matrix = _matrix(rows, columns, set(log1p))
    target = np.asarray([np.nan if row.get(target_key) is None else float(row[target_key]) for row in rows])
    keep = [columns.index(name) for name in kept]
    mean = np.asarray([frozen_model["mean"][name] for name in kept])
    std = np.asarray([frozen_model["std"][name] for name in kept])
    present = np.isfinite(matrix[:, keep]).all(axis=1) & np.isfinite(target)
    scaled = (matrix[present][:, keep] - mean) / std
    return {"x": scaled, "y": target[present], "index": np.where(present)[0]}


def brier(y: np.ndarray, p: np.ndarray) -> float | None:
    if y.size == 0:
        return None
    return float(brier_score_loss(y, np.clip(p, 1e-6, 1 - 1e-6)))


def metric_block(y: np.ndarray, p: np.ndarray) -> dict:
    if y.size == 0:
        return {"valid_sample_count": 0}
    block = {
        "valid_sample_count": int(y.size),
        "positive_outcome_count": int(np.sum(y == 1)),
        "negative_outcome_count": int(np.sum(y == 0)),
        "brier_score": brier(y, p),
        "log_loss": float(log_loss(y, np.clip(p, 1e-6, 1 - 1e-6), labels=[0, 1])),
        "mean_predicted_probability": float(np.mean(p)),
        "observed_event_probability": float(np.mean(y)),
        "roc_auc": None,
        "precision_recall_auc": None,
    }
    if block["positive_outcome_count"] > 0 and block["negative_outcome_count"] > 0:
        block["roc_auc"] = float(roc_auc_score(y, p))
        block["precision_recall_auc"] = float(average_precision_score(y, p))
    return block


def activity_group(score: float, low: float, high: float) -> str:
    if score < low:
        return "LOW_ACTIVITY"
    if score > high:
        return "HIGH_ACTIVITY"
    return "NORMAL_ACTIVITY"


def thresholds(scores: np.ndarray) -> dict:
    p33, p67 = np.quantile(scores, [0.33, 0.67])
    return {"p33": float(p33), "p67": float(p67)}


def _loss(y: np.ndarray, p: np.ndarray) -> float:
    return float(log_loss(y, np.clip(p, 1e-6, 1 - 1e-6), labels=[0, 1]))


def paired_bootstrap(y: np.ndarray, p_base: np.ndarray, p_new: np.ndarray, days: np.ndarray, iterations: int, seed: int) -> dict:
    """Positive values mean the new model has the lower score."""
    rng = np.random.default_rng(seed)
    names = np.unique(days)
    groups = {name: np.where(days == name)[0] for name in names}
    brier_diff = np.empty(iterations)
    loss_diff = np.empty(iterations)
    for i in range(iterations):
        chosen = rng.choice(names, size=names.size, replace=True)
        index = np.concatenate([groups[name] for name in chosen])
        brier_diff[i] = brier(y[index], p_base[index]) - brier(y[index], p_new[index])
        loss_diff[i] = _loss(y[index], p_base[index]) - _loss(y[index], p_new[index])
    def pack(stats: np.ndarray) -> dict:
        low, high = np.quantile(stats, [0.025, 0.975])
        return {"mean": float(stats.mean()), "low": float(low), "high": float(high), "includes_zero": bool(low <= 0 <= high)}
    return {"iterations": iterations, "brier": pack(brier_diff), "log_loss": pack(loss_diff)}


def day_cluster_bootstrap(y: np.ndarray, p_a: np.ndarray, p_b: np.ndarray, days: np.ndarray, iterations: int, seed: int) -> dict:
    """Resample whole days. The statistic is Brier(a) - Brier(b) on the paired rows."""
    rng = np.random.default_rng(seed)
    names = np.unique(days)
    if names.size == 0:
        return {"iterations": 0, "low": None, "high": None, "includes_zero": None}
    groups = {name: np.where(days == name)[0] for name in names}
    stats = np.empty(iterations)
    for i in range(iterations):
        chosen = rng.choice(names, size=names.size, replace=True)
        index = np.concatenate([groups[name] for name in chosen])
        stats[i] = brier(y[index], p_a[index]) - brier(y[index], p_b[index])
    low, high = np.quantile(stats, [0.025, 0.975])
    return {
        "iterations": iterations,
        "mean": float(stats.mean()),
        "low": float(low),
        "high": float(high),
        "includes_zero": bool(low <= 0 <= high),
    }


def leave_one_day(y: np.ndarray, p: np.ndarray, days: np.ndarray) -> list[dict]:
    rows = []
    for name in np.unique(days):
        hold = days == name
        rows.append({
            "day": str(name),
            "brier_on_day": brier(y[hold], p[hold]),
            "brier_without_day": brier(y[~hold], p[~hold]),
            "n_on_day": int(hold.sum()),
        })
    return rows


def calibration_curve(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict]:
    edges = np.linspace(0, 1, bins + 1)
    rows = []
    for left, right in zip(edges[:-1], edges[1:]):
        if right == 1:
            chosen = (p >= left) & (p <= right)
        else:
            chosen = (p >= left) & (p < right)
        if not chosen.any():
            continue
        rows.append({
            "bin_left": float(left),
            "bin_right": float(right),
            "n": int(chosen.sum()),
            "mean_predicted": float(p[chosen].mean()),
            "observed_rate": float(y[chosen].mean()),
        })
    return rows
