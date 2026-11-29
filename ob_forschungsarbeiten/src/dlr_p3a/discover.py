"""Retrospective contrasts. Future labels choose the groups and never the features."""

from __future__ import annotations

import numpy as np

COMPARISONS = (
    ("UP_VERSUS_DOWN", "UP_FIRST", "DOWN_FIRST"),
    ("UP_VERSUS_RANGE", "UP_FIRST", "RANGE_NO_TARGET"),
    ("DOWN_VERSUS_RANGE", "DOWN_FIRST", "RANGE_NO_TARGET"),
)


def family_of(name: str) -> str:
    if name.startswith("residual"):
        return "IMPACT_RESIDUAL"
    if "opi" in name:
        return "OPI"
    if "repl_" in name:
        return "REPLENISHMENT"
    if "book_" in name:
        return "DYNAMIC_BOOK"
    if "_z" in name:
        return "STATIC_ZONE"
    if "rel_" in name:
        return "DEPTH_NORMALIZED_PRESSURE"
    if "_d" in name and any(part in name for part in ("bid_", "ask_")):
        return "STATIC_BOOK"
    if any(part in name for part in ("buy", "sell", "delta", "imbalance", "cvd", "total")):
        return "TRADE_FLOW"
    return "PRICE_VOLATILITY"


def _numeric(values) -> np.ndarray | None:
    if not values or isinstance(values[0], str):
        return None
    try:
        return np.asarray([np.nan if item is None else item for item in values], dtype=float)
    except (TypeError, ValueError):
        return None


def match_pairs(prior, vol, total, outcome, direction) -> tuple[list[tuple[int, int]], int]:
    """Nearest neighbor on past features only. Future returns are not an input."""
    prior = np.asarray(prior, dtype=float)
    vol = np.asarray(vol, dtype=float)
    total = np.asarray(total, dtype=float)
    logged = np.log1p(np.clip(total, 0, None))
    scales = []
    for arr in (prior, vol, logged):
        finite = arr[np.isfinite(arr)]
        scale = float(finite.std(ddof=1)) if finite.size > 1 else 0.0
        scales.append(scale if scale > 0 else None)
    ups = [i for i, name in enumerate(outcome) if name == "UP_FIRST"]
    downs = [i for i, name in enumerate(outcome) if name == "DOWN_FIRST"]
    used: set[int] = set()
    pairs = []
    for i in ups:
        best = None
        best_d = None
        for j in downs:
            if j in used or direction[i] != direction[j]:
                continue
            parts = (prior[i], prior[j], vol[i], vol[j], total[i], total[j])
            if not np.all(np.isfinite(parts)):
                continue
            dist = 0.0
            terms = (abs(prior[i] - prior[j]), abs(vol[i] - vol[j]), abs(logged[i] - logged[j]))
            for term, scale in zip(terms, scales):
                if scale is not None:
                    dist += term / scale
            if best_d is None or dist < best_d:
                best_d = dist
                best = j
        if best is not None and best_d is not None and best_d <= 3.0:
            used.add(best)
            pairs.append((int(i), int(best)))
    paired_up = {i for i, _j in pairs}
    unmatched = sum(1 for i in ups if i not in paired_up) + sum(1 for j in downs if j not in used)
    return pairs, unmatched


def _contrast(values: np.ndarray, left_mask: np.ndarray, right_mask: np.ndarray) -> dict:
    from src.dlr_p3a.analyze import cohens_d

    left = values[left_mask]
    right = values[right_mask]
    left = left[np.isfinite(left)]
    right = right[np.isfinite(right)]
    diff = None
    if left.size and right.size:
        diff = float(np.median(left) - np.median(right))
    return {
        "n_left": int(left.size),
        "n_right": int(right.size),
        "median_left": None if left.size == 0 else float(np.median(left)),
        "median_right": None if right.size == 0 else float(np.median(right)),
        "median_diff": diff,
        "cohens_d": cohens_d(left, right),
    }


def effect_rows(day: str, features: dict, labels: dict, grid: str, mask: np.ndarray) -> list[dict]:
    outcome = np.asarray(labels["g1s_025"])
    direction = np.asarray(features["prior_dir"])
    move = np.isin(outcome, ("UP_FIRST", "DOWN_FIRST"))
    flat = outcome == "RANGE_NO_TARGET"
    continuation = ((direction == "up") & (outcome == "UP_FIRST")) | ((direction == "down") & (outcome == "DOWN_FIRST"))
    reversal = ((direction == "up") & (outcome == "DOWN_FIRST")) | ((direction == "down") & (outcome == "UP_FIRST"))
    groups = list(COMPARISONS) + [
        ("MOVE_VERSUS_RANGE", None, None),
        ("CONTINUATION_VERSUS_REVERSAL", None, None),
    ]
    rows = []
    for name, values in features.items():
        arr = _numeric(values)
        if arr is None or name == "t":
            continue
        for comp, left_name, right_name in groups:
            if comp == "MOVE_VERSUS_RANGE":
                left_mask = mask & move
                right_mask = mask & flat
            elif comp == "CONTINUATION_VERSUS_REVERSAL":
                left_mask = mask & continuation
                right_mask = mask & reversal
            else:
                left_mask = mask & (outcome == left_name)
                right_mask = mask & (outcome == right_name)
            stat = _contrast(arr, left_mask, right_mask)
            rows.append({
                "feature": name,
                "family": family_of(name),
                "day": day,
                "comparison": comp,
                "grid": grid,
                **stat,
            })
    return rows


def select_candidates(rows: list[dict], prior_abs_d: dict, crash_sign: dict, volatility: set[str] | None = None) -> list[dict]:
    """Frozen rule. A sign that flips across days is not averaged into a candidate."""
    kept = []
    names = sorted({row["feature"] for row in rows})
    for name in names:
        if volatility and name in volatility:
            continue
        pair = {}
        for day in ("2026-11-26", "2026-11-27"):
            found = [
                row for row in rows
                if row["feature"] == name and row["day"] == day and row["comparison"] == "UP_VERSUS_DOWN" and row["grid"] == "nonoverlap_900"
            ]
            if len(found) != 1:
                pair = {}
                break
            pair[day] = found[0]
        if len(pair) != 2:
            continue
        signs = []
        ok = True
        for day, row in pair.items():
            diff = row["median_diff"]
            effect = row["cohens_d"]
            if diff is None or effect is None or diff == 0:
                ok = False
                break
            if row["n_left"] < 8 or row["n_right"] < 8 or abs(effect) < 0.2:
                ok = False
                break
            if abs(effect) < prior_abs_d.get(day, 0.0) + 0.05:
                ok = False
                break
            signs.append(1 if diff > 0 else -1)
        if not ok or signs[0] != signs[1]:
            continue
        if crash_sign.get(name) != signs[0]:
            continue
        kept.append({
            "feature": name,
            "family": family_of(name),
            "effect_direction": "higher_before_UP_FIRST" if signs[0] > 0 else "higher_before_DOWN_FIRST",
            "day_1_d": pair["2026-11-26"]["cohens_d"],
            "day_2_d": pair["2026-11-27"]["cohens_d"],
            "day_1_n": [pair["2026-11-26"]["n_left"], pair["2026-11-26"]["n_right"]],
            "day_2_n": [pair["2026-11-27"]["n_left"], pair["2026-11-27"]["n_right"]],
            "min_abs_d": min(abs(pair["2026-11-26"]["cohens_d"]), abs(pair["2026-11-27"]["cohens_d"])),
        })
    kept.sort(key=lambda item: item["min_abs_d"], reverse=True)
    return kept[:5]


def percentiles(values: np.ndarray) -> dict:
    values = values[np.isfinite(values)]
    if values.size == 0:
        return {"n": 0}
    qs = np.quantile(values, [0.25, 0.5, 0.75, 0.9, 0.95, 0.99])
    return {
        "n": int(values.size),
        "median": float(qs[1]),
        "p25": float(qs[0]),
        "p50": float(qs[1]),
        "p75": float(qs[2]),
        "p90": float(qs[3]),
        "p95": float(qs[4]),
        "p99": float(qs[5]),
        "maximum": float(values.max()),
    }
