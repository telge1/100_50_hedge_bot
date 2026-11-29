"""MC3A historical 5m PD1 runner helpers (dry-run preflight; writes gated to MC3B)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from research_charts.live_micro_lld_v2_ch_test.active_snapshot.rolling_calendar import (
    assert_rolling_coverage_for_symbol,
    data_earliest_for_symbol,
)
from research_charts.multicoin_pd1_scope_v1 import assert_safe_write_target, resolve_multicoin_pd1_scope
from research_charts.service import _timeframe_seconds


def parse_utc(value: str) -> datetime:
    s = str(value).strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def align_5m_close(dt: datetime) -> datetime:
    dt = dt.astimezone(timezone.utc)
    minute = (dt.minute // 5) * 5
    return dt.replace(minute=minute, second=0, microsecond=0)


def enumerate_decision_closes_between(
    start: datetime,
    end: datetime,
    timeframe: str,
) -> list[datetime]:
    step = timedelta(seconds=int(_timeframe_seconds(timeframe)))
    t = start.astimezone(timezone.utc)
    end_u = end.astimezone(timezone.utc)
    out: list[datetime] = []
    while t <= end_u:
        out.append(t)
        t += step
    return out


def preflight(
    *,
    symbol: str,
    pipeline_line_id: str,
    start: datetime,
    end: datetime,
    dry_run: bool,
) -> dict[str, Any]:
    scope = resolve_multicoin_pd1_scope(symbol)
    assert_safe_write_target(
        scope.symbol,
        pipeline_line_id,
        allow_doge_production=False,
    )
    if scope.pipeline_line_id != pipeline_line_id:
        raise ValueError("pipeline_line_id does not match resolved scope")
    if start > end:
        raise ValueError("start after end")
    earliest = data_earliest_for_symbol(scope.symbol)
    hf_start = assert_rolling_coverage_for_symbol(start, scope.symbol, months=4)
    hf_end = assert_rolling_coverage_for_symbol(end, scope.symbol, months=4)
    closes = enumerate_decision_closes_between(start, end, scope.timeframe)
    if not closes:
        raise ValueError("empty close range")
    return {
        "scope": scope.to_dict(),
        "dry_run": dry_run,
        "data_earliest_utc": earliest.isoformat(),
        "history_from_start": hf_start.isoformat(),
        "history_from_end": hf_end.isoformat(),
        "close_count": len(closes),
        "first_close": closes[0].isoformat(),
        "last_close": closes[-1].isoformat(),
        "origin_namespace": scope.origin_namespace,
    }
