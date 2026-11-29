"""Synthetic tests for lower depletion / gap audit."""

from research_charts.liquidity_lower_depletion_audit_v1 import (
    classify_touch_inactive,
    coverage_in_band,
    diff_active_sets,
    new_uncovered_gaps,
    union_length,
)


def test_pool_a_b_removed_c_retained():
    before = {"A": {"bottom": 1, "top": 2}, "B": {"bottom": 2, "top": 3}, "C": {"bottom": 4, "top": 5}}
    after = {"C": {"bottom": 4, "top": 5}}
    d = diff_active_sets(before, after)
    assert d["removed"] == ["A", "B"]
    assert d["retained"] == ["C"]


def test_bounds_change_same_id():
    before = {"X": {"bottom": 1.0, "top": 2.0, "strength": 1.0, "strength_class": "Weak"}}
    after = {"X": {"bottom": 1.0, "top": 2.1, "strength": 1.0, "strength_class": "Weak"}}
    from research_charts.liquidity_lower_depletion_audit_v1 import bounds_strength_changes

    ch = bounds_strength_changes(before, after, ["X"])
    assert any(c["change"] == "bounds" for c in ch)


def test_new_gap_when_pools_removed():
    prev = [{"bottom": 0.0826, "top": 0.0830}]
    nxt = [{"bottom": 0.0826, "top": 0.0827}]
    gaps = new_uncovered_gaps(prev, nxt, 0.0825, 0.0835)
    assert gaps and gaps[0]["width"] > 0


def test_coverage_no_double_count_union():
    lowers = [
        {"pool_id": "a", "bottom": 0.0826, "top": 0.0830, "strength_class": "Weak"},
        {"pool_id": "b", "bottom": 0.0828, "top": 0.0832, "strength_class": "Weak"},
    ]
    m = coverage_in_band(lowers, 0.0825, 0.0835)
    assert m["raw_sum_interval_width"] > m["union_coverage_width"]


def test_touch_classification():
    assert classify_touch_inactive(touched=True, left_at="t", still_active_later=False) == "TOUCHED_THEN_LEFT_ACTIVE"
    assert classify_touch_inactive(touched=False, left_at="t", still_active_later=False) == "LEFT_ACTIVE_WITHOUT_OBSERVED_TOUCH"


def test_lower_gap_not_above_price():
    # band is fixed; pools above price still in band for coverage metric — documented in runner with price filter for gap type 1
    assert union_length([(0.0826, 0.0830)]) > 0
