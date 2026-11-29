"""UTC calendar-month rolling history (research only)."""

from __future__ import annotations

import calendar
from datetime import datetime, timezone

HISTORY_POLICY_ROLLING_4M = "ROLLING_4_CALENDAR_MONTHS"
DOGE_DATA_EARLIEST = datetime(2025, 12, 11, 0, 0, tzinfo=timezone.utc)


def data_earliest_for_symbol(symbol: str) -> datetime:
    """Symbol-specific first reliable 1m history (UTC). Defaults to DOGE when unknown."""
    sym = str(symbol).strip().upper()
    try:
        from research_charts.multicoin_pd1_scope_v1 import _SYMBOL_DATA_EARLIEST_UTC

        key = _SYMBOL_DATA_EARLIEST_UTC.get(sym)
        if key:
            y, m, d = (int(x) for x in key.split("-"))
            return datetime(y, m, d, 0, 0, tzinfo=timezone.utc)
    except ImportError:
        pass
    return DOGE_DATA_EARLIEST


def assert_rolling_coverage_for_symbol(
    decision_close: datetime,
    symbol: str,
    *,
    months: int = 4,
) -> datetime:
    return assert_rolling_coverage(
        decision_close,
        months=months,
        data_earliest=data_earliest_for_symbol(symbol),
    )


def subtract_calendar_months(dt: datetime, months: int) -> datetime:
    dt = dt.astimezone(timezone.utc)
    y, m = dt.year, dt.month
    m -= int(months)
    while m <= 0:
        m += 12
        y -= 1
    d = min(dt.day, calendar.monthrange(y, m)[1])
    return dt.replace(year=y, month=m, day=d)


def rolling_history_from_close(decision_close: datetime, months: int = 4) -> datetime:
    return subtract_calendar_months(decision_close.astimezone(timezone.utc), months)


def assert_rolling_coverage(
    decision_close: datetime,
    *,
    months: int = 4,
    data_earliest: datetime = DOGE_DATA_EARLIEST,
) -> datetime:
    fc = rolling_history_from_close(decision_close, months)
    if fc < data_earliest:
        raise ValueError(
            f"OUT_OF_COVERAGE: history_from_close {fc.isoformat()} "
            f"before data earliest {data_earliest.isoformat()}"
        )
    return fc
