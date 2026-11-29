"""MC3A runner preflight (no ClickHouse engine required)."""

from __future__ import annotations

from research_charts.mc3a_historical_runner_v1 import enumerate_decision_closes_between, preflight


def test_preflight_sol_may_2026_window():
    from datetime import datetime, timezone

    scope_line = "historical_mixed_frozen_sol_jan_nov_2026_v1_5mpd1_v1"
    start = datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 5, 1, 0, 55, tzinfo=timezone.utc)
    rep = preflight(
        symbol="SOLUSDT",
        pipeline_line_id=scope_line,
        start=start,
        end=end,
        dry_run=True,
    )
    assert rep["scope"]["symbol"] == "SOLUSDT"
    assert rep["scope"]["pipeline_line_id"] == scope_line
    assert rep["close_count"] == 12


def test_enumerate_5m_closes_causal_steps():
    from datetime import datetime, timezone

    start = datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 5, 1, 0, 10, tzinfo=timezone.utc)
    closes = enumerate_decision_closes_between(start, end, "5m")
    assert len(closes) == 3
    assert (closes[1] - closes[0]).total_seconds() == 300
