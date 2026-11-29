"""Reduced causal features. Window edges are the P3A edges."""

from __future__ import annotations

import csv
import gzip
from collections import Counter

import numpy as np

from src.dlr_p2.conventions import DISTANCES
from src.dlr_p3.measure import coverage_sum, pct_change
from src.dlr_p3a.analyze import _at, _opi, _trade_block, cvd_change, cvd_line, decisions
from src.dlr_p4.outcomes import crosses_midnight, label_row

DIST_INDEX = {key: i for i, (key, _dist) in enumerate(DISTANCES)}


def bounds(t: int, width: int) -> dict:
    """Trades use [t-width, t). Book changes use [t-width+1, t+1). State t is known at T."""
    return {"trade": (t - width, t), "book": (t - width + 1, t + 1), "start": t - width, "end": t}


def _range_vol(mid: np.ndarray, t: int, width: int) -> tuple[float | None, float | None, float | None]:
    signed = pct_change(_at(mid, t), _at(mid, t - width))
    path = mid[t - width : t + 1]
    if path.size != width + 1 or not np.isfinite(path).all() or np.any(path <= 0):
        return signed, None, None
    logs = np.diff(np.log(path))
    vol = float(np.std(logs, ddof=1)) if logs.size > 1 else None
    span = (float(path.max()) / float(path.min()) - 1.0) * 100.0
    return signed, span, vol


def _cvd(cvd: np.ndarray, segment: np.ndarray, t: int, width: int) -> float | None:
    value = cvd_change(cvd, segment, t, width)
    if value is not None:
        return value
    if t == width and int(segment[t - 1]) >= 0 and int(segment[0]) == int(segment[t - 1]) and np.isfinite(cvd[t - 1]):
        return float(cvd[t - 1])
    return None


def _book(series: dict, t: int, width: int, side: int) -> float | None:
    segment = series["book"][t - width + 1 : t + 1, DIST_INDEX["100"], side]
    total, _cover = coverage_sum(segment)
    return total


def audit_trades(path: str) -> dict:
    ids: set[str] = set()
    duplicate = 0
    rows = 0
    symbols = Counter()
    sides = Counter()
    with gzip.open(path, "rt", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        for rec in reader:
            rows += 1
            symbols[rec.get("symbol", "")] += 1
            sides[rec.get("side", "")] += 1
            trade_id = rec.get("trdMatchID") or rec.get("trade_id")
            if trade_id:
                if trade_id in ids:
                    duplicate += 1
                else:
                    ids.add(trade_id)
    return {
        "rows": rows,
        "fields": list(fields),
        "symbols": dict(symbols),
        "sides": dict(sides),
        "duplicate_trade_ids": duplicate,
        "trade_id_field": "trdMatchID" if "trdMatchID" in fields else ("trade_id" if "trade_id" in fields else None),
    }


def feature_row(series: dict, trades: dict, cvd: np.ndarray, segment: np.ndarray, t: int) -> dict:
    mid = series["mid"]
    row: dict = {"t": int(t)}
    for width, tag in ((300, "5m"), (900, "15m")):
        signed, span, vol = _range_vol(mid, t, width)
        row[f"previous_price_range_{tag}"] = span
        row[f"realized_volatility_{tag}"] = vol
        row[f"absolute_price_return_{tag}"] = None if signed is None else abs(signed)
    row["signed_return_5m"] = pct_change(_at(mid, t), _at(mid, t - 300))
    row["signed_return_lag_10m_to_5m"] = pct_change(_at(mid, t - 300), _at(mid, t - 600))
    for width, tag in ((60, "1m"), (300, "5m"), (900, "15m")):
        pair = _trade_block(trades, t, width)
        row[f"total_trade_notional_{tag}"] = None if pair is None else pair["total"]
        row[f"trade_count_{tag}"] = None if pair is None else pair["buy_n"] + pair["sell_n"]
        if width in (300, 900):
            row[f"absolute_trade_imbalance_{tag}"] = None if pair is None or pair["total"] <= 0 else abs(pair["delta"] / pair["total"])
            row[f"cvd_change_{tag}"] = None if pair is None else _cvd(cvd, segment, t, width)
        if width == 60:
            row["sell_trade_count_1m"] = None if pair is None else pair["sell_n"]
        if width == 900:
            row["buy_trade_count_15m"] = None if pair is None else pair["buy_n"]
            row["canonical_opi_15m"] = None if pair is None else _opi(
                pct_change(_at(mid, t), _at(mid, t - width)), pair["buy"], pair["sell"], _opi_fn()
            )
    buy_lag = _trade_block(trades, t - 300, 300)
    sell_lag = _trade_block(trades, t - 600, 300)
    row["buy_notional_lag_10m_to_5m"] = None if buy_lag is None else buy_lag["buy"]
    row["sell_notional_lag_15m_to_10m"] = None if sell_lag is None else sell_lag["sell"]
    row["canonical_opi_5m"] = None
    row["observed_bid_replenishment_notional_5m"] = float(series["repl_notional"][t - 300 + 1 : t + 1, 1].sum())
    row["observed_ask_replenishment_notional_5m"] = float(series["repl_notional"][t - 300 + 1 : t + 1, 0].sum())
    row["observed_total_replenishment_notional_lag_5m_to_3m"] = float(series["repl_notional"][t - 300 + 1 : t - 180 + 1].sum())
    bid = _book(series, t, 300, 1)
    ask = _book(series, t, 300, 0)
    row["bid_book_change_5m"] = bid
    row["ask_book_change_5m"] = ask
    row["total_book_change_5m"] = None if bid is None or ask is None else bid + ask
    row["bid_resistance_025"] = _at(series["resistance"][:, DIST_INDEX["025"], 1], t)
    row["ask_resistance_025"] = _at(series["resistance"][:, DIST_INDEX["025"], 0], t)
    row["bid_resistance_100"] = _at(series["resistance"][:, DIST_INDEX["100"], 1], t)
    row["ask_resistance_100"] = _at(series["resistance"][:, DIST_INDEX["100"], 0], t)
    return row


_OPI = None


def _opi_fn():
    global _OPI
    if _OPI is None:
        from research_charts.orderflow_price_impact_v1 import compute_opi_metrics
        _OPI = compute_opi_metrics
    return _OPI


def build_day(series: dict, trades: dict, day_s: int) -> tuple[list[dict], list[dict]]:
    cvd, segment = cvd_line(trades["buy"], trades["sell"], trades["gaps"], day_s)
    features = []
    labels = []
    for t in decisions():
        t = int(t)
        if crosses_midnight(t, 5, 1800):
            continue
        features.append(feature_row(series, trades, cvd, segment, t))
        labels.append(label_row(series, trades, t))
    return features, labels
