"""Coverage and month-math checks. No engine run."""

from datetime import datetime, timezone

from research_charts.live_micro_lld_v2_ch_test.phase11o_single_worker_benchmark.estimate import (
    MONTH_CLOSES,
    classify_coverage,
    month_seconds,
    percentile,
    three_worker_makespan,
)

HISTORY = datetime(2025, 12, 11, tzinfo=timezone.utc)


def test_warmup_before_history_is_blocked():
    assert classify_coverage(datetime(2024, 10, 3, tzinfo=timezone.utc), HISTORY) == "BLOCKED_INCOMPLETE_WARMUP"
    assert classify_coverage(datetime(2025, 6, 13, tzinfo=timezone.utc), HISTORY) == "BLOCKED_INCOMPLETE_WARMUP"
    assert classify_coverage(datetime(2026, 3, 25, 12, tzinfo=timezone.utc), HISTORY) == "MEASURABLE"


def test_month_formula_and_sensitivity():
    assert MONTH_CLOSES == {"5m": 8640, "15m": 2880, "4h": 180}
    assert month_seconds(8, 0.5, "4h") == 8 + 180 * 0.5
    assert percentile([1, 2, 3, 4], 0.5) == 2
    assert three_worker_makespan([10, 9, 8, 1]) == 10
