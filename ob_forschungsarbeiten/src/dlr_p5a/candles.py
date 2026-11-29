"""Read-only 1m candle access and day-level audit."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from src.dlr_p4.io_util import atomic_write_json


@dataclass(frozen=True)
class DayCandles:
    open_time: np.ndarray
    close_time: np.ndarray
    open_: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    is_closed: np.ndarray

    def open_sec(self) -> np.ndarray:
        """Seconds since UTC midnight for each bar open."""
        return (self.open_time.astype("datetime64[s]").astype(np.int64) % 86_400).astype(np.int64)


def _load_clickhouse():
    import sys
    from pathlib import Path as P

    dash = P(__file__).resolve().parents[3] / "backtester" / "short" / "dashboard"
    if str(dash) not in sys.path:
        sys.path.insert(0, str(dash))
    from research_charts.clickhouse_config import load_clickhouse_config
    import clickhouse_connect

    return load_clickhouse_config, clickhouse_connect


def fetch_day(symbol: str, day: str, exchange: str = "bybit") -> DayCandles:
    load_clickhouse_config, clickhouse_connect = _load_clickhouse()
    cfg = load_clickhouse_config()
    start = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    sql = f"""
        SELECT open_time, close_time, open, high, low, close, is_closed
        FROM {cfg.database}.{cfg.table} FINAL
        WHERE exchange = {{exchange:String}}
          AND symbol = {{symbol:String}}
          AND interval = '1m'
          AND is_closed = 1
          AND open_time >= {{start:DateTime64(3, 'UTC')}}
          AND open_time < {{end:DateTime64(3, 'UTC')}}
        ORDER BY open_time
    """
    client = clickhouse_connect.get_client(**cfg.connect_kwargs())
    try:
        result = client.query(
            sql,
            parameters={"exchange": exchange, "symbol": symbol.upper(), "start": start, "end": end},
        )
    finally:
        client.close()
    cols = result.result_columns
    if not cols or not cols[0]:
        return DayCandles(
            open_time=np.array([], dtype="datetime64[ms]"),
            close_time=np.array([], dtype="datetime64[ms]"),
            open_=np.array([]),
            high=np.array([]),
            low=np.array([]),
            close=np.array([]),
            is_closed=np.array([], dtype=bool),
        )
    open_time = np.array(cols[0], dtype="datetime64[ms]")
    close_time = np.array(cols[1], dtype="datetime64[ms]")
    return DayCandles(
        open_time=open_time,
        close_time=close_time,
        open_=np.asarray(cols[2], dtype=float),
        high=np.asarray(cols[3], dtype=float),
        low=np.asarray(cols[4], dtype=float),
        close=np.asarray(cols[5], dtype=float),
        is_closed=np.asarray(cols[6], dtype=bool),
    )


def cache_path(cache_dir: Path, day: str) -> Path:
    return cache_dir / f"{day}.parquet"


def write_day_cache(path: Path, bars: DayCandles, day_label: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.table(
        {
            "day": [day_label] * len(bars.open_),
            "open_time": bars.open_time,
            "close_time": bars.close_time,
            "open": bars.open_,
            "high": bars.high,
            "low": bars.low,
            "close": bars.close,
            "is_closed": bars.is_closed,
        }
    )
    pq.write_table(table, path)


def read_day_cache(path: Path) -> DayCandles:
    table = pq.read_table(path)
    return DayCandles(
        open_time=table["open_time"].to_numpy(),
        close_time=table["close_time"].to_numpy(),
        open_=table["open"].to_numpy(zero_copy_only=False).astype(float),
        high=table["high"].to_numpy(zero_copy_only=False).astype(float),
        low=table["low"].to_numpy(zero_copy_only=False).astype(float),
        close=table["close"].to_numpy(zero_copy_only=False).astype(float),
        is_closed=table["is_closed"].to_numpy(zero_copy_only=False).astype(bool),
    )


def load_or_fetch(cache_dir: Path, symbol: str, day: str, exchange: str) -> DayCandles:
    path = cache_path(cache_dir, day)
    if path.exists():
        return read_day_cache(path)
    bars = fetch_day(symbol, day, exchange)
    write_day_cache(path, bars, day_label=day)
    return bars


def audit_day(bars: DayCandles, day: str) -> dict:
    open_sec = bars.open_sec()
    expected = 1440
    n = int(open_sec.size)
    dup = int(n - np.unique(open_sec).size) if n else 0
    gaps = 0
    if n > 1:
        diffs = np.diff(np.sort(open_sec))
        gaps = int(np.sum(diffs > 60))
    ohlc_ok = True
    if n:
        ohlc_ok = bool(
            np.all(bars.high >= bars.low)
            and np.all(bars.high >= bars.open_)
            and np.all(bars.high >= bars.close)
            and np.all(bars.low <= bars.open_)
            and np.all(bars.low <= bars.close)
            and np.all(bars.open_ > 0)
            and np.all(bars.close > 0)
        )
    return {
        "day": day,
        "n_bars": n,
        "expected_bars": expected,
        "duplicate_open_minutes": dup,
        "interior_gaps_gt_60s": gaps,
        "ohlc_consistent": ohlc_ok,
        "first_open_sec": int(open_sec.min()) if n else None,
        "last_open_sec": int(open_sec.max()) if n else None,
        "complete_day": n == expected and gaps == 0 and dup == 0,
    }


def audit_range(days: list[str], symbol: str, cache_dir: Path, exchange: str, out_path: Path) -> dict:
    rows = []
    blockers = []
    for day in days:
        bars = load_or_fetch(cache_dir, symbol, day, exchange)
        row = audit_day(bars, day)
        rows.append(row)
        if not row["complete_day"]:
            blockers.append(day)
    payload = {
        "symbol": symbol,
        "exchange": exchange,
        "days": len(days),
        "incomplete_days": blockers,
        "rows": rows,
        "data_quality_blocked": len(blockers) > 0,
    }
    atomic_write_json(out_path, payload)
    return payload


def coverage_query(symbol: str) -> dict:
    load_clickhouse_config, clickhouse_connect = _load_clickhouse()
    cfg = load_clickhouse_config()
    client = clickhouse_connect.get_client(**cfg.connect_kwargs())
    try:
        r = client.query(
            f"""
            SELECT min(open_time), max(open_time), count()
            FROM {cfg.database}.{cfg.table} FINAL
            WHERE exchange = 'bybit' AND symbol = {{sym:String}} AND interval = '1m' AND is_closed = 1
            """,
            parameters={"sym": symbol.upper()},
        )
    finally:
        client.close()
    first, last, count = r.result_rows[0]
    return {
        "first_open_utc": str(first),
        "last_open_utc": str(last),
        "closed_bar_count": int(count),
        "table": f"{cfg.database}.{cfg.table}",
    }