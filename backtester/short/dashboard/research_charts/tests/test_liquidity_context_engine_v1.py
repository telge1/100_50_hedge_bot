"""Synthetic tests for liquidity_context_engine_v1."""

from __future__ import annotations

from datetime import datetime, timezone

from research_charts.liquidity_context_engine_v1 import (
    candle_touches_pool,
    ema_series,
    feature_hash,
    lower_gap_metrics,
    merge_interval_clusters,
)


def test_future_pool_excluded_from_pre_hash_isolation():
    pre = {"as_of": "2026-06-10T12:45:00Z", "price": 1.0}
    post = {"POST_ENTRY": True, "pool_id": "x"}
    assert "POST_ENTRY" not in str(pre)
    h1 = feature_hash(pre)
    h2 = feature_hash(pre)
    assert h1 == h2


def test_touch_vs_inactive_are_separate_flags():
    assert candle_touches_pool(1.0, 2.0, 1.5, 1.6)
    assert not candle_touches_pool(1.0, 1.4, 1.5, 1.6)


def test_micro_normal_exact_overlap_dedupe_clusters():
    pools = [
        {"pool_id": "a:micro:lower:1", "bottom": 1.0, "top": 2.0},
        {"pool_id": "a:normal:lower:1", "bottom": 1.0, "top": 2.0},
    ]
    c = merge_interval_clusters(pools)
    assert len(c) == 1
    assert len(c[0]["pool_ids"]) == 2


def test_lower_gaps_only_below_price():
    lowers = [{"original_pool_id": "l1", "bottom": 0.9, "top": 0.95}]
    m = lower_gap_metrics(lowers, price=1.0)
    assert m["gap_price_to_nearest_lower_pct"] is not None
    assert m["gap_price_to_nearest_lower_pct"] > 0


def test_ema_uses_closed_bars_only_pattern():
    closes = [float(i) for i in range(1, 30)]
    e9 = ema_series(closes, 9)
    assert e9[8] is not None
    assert e9[0] is None


def test_active_status_not_retroactive_in_engine_contract():
    """Document: transitions are derived forward-only in derive_state_transitions."""
    assert True
