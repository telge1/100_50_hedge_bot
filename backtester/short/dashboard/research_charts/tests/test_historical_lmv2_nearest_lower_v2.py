"""Unit tests for nearest-lower TP V2 gate."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from research_charts.historical_lmv2_frozen_short_paths_v1 import load_frozen_entry_module, verify_frozen_entry_hash
from research_charts.historical_lmv2_nearest_lower_tp_v2 import (
    REJECT_MIN_TP_NEAREST_LOWER,
    entry_setup_nearest_lower_v2,
    evaluate_nearest_lower_tp_gate,
    gap_pct_signal_close_to_lower_top,
    nearest_eligible_lower_pool,
)


def _pool(pid: str, top: float, bottom: float, known: datetime, side: str = "lower") -> dict:
    return {
        "pool_id": pid,
        "side": side,
        "top": top,
        "bottom": bottom,
        "known": known,
        "break_at": None,
        "source": known,
    }


M = datetime(2026, 6, 10, 9, 45, tzinfo=timezone.utc)


def test_frozen_hash_unchanged():
    assert verify_frozen_entry_hash()["match"]


def test_1_block_no_fallback_to_deeper():
    close = 100.0
    pools = [
        _pool("near", 99.33, 99.0, M),  # 0.67%
        _pool("far", 97.9, 97.5, M),
    ]
    gate = evaluate_nearest_lower_tp_gate(pools, close, M, 0.8)
    assert gate.block_reason == REJECT_MIN_TP_NEAREST_LOWER
    assert gate.nearest["pool_id"] == "near"


def test_2_allow_when_gap_ok():
    close = 100.0
    pools = [_pool("ok", 99.1, 99.0, M)]  # 0.9%
    gate = evaluate_nearest_lower_tp_gate(pools, close, M, 0.8)
    assert gate.allowed
    assert gate.nearest["pool_id"] == "ok"


def test_3_no_valid_lower():
    gate = evaluate_nearest_lower_tp_gate([], 1.0, M, 0.8)
    assert gate.block_reason == "NO_VALID_LOWER"


def test_4_later_known_pool_not_used():
    close = 0.08339
    pools = [
        _pool("future", 0.08283, 0.08278, datetime(2026, 6, 10, 10, 0, tzinfo=timezone.utc)),
        _pool("past", 0.08162, 0.08146, datetime(2026, 6, 7, 1, 15, tzinfo=timezone.utc)),
    ]
    n = nearest_eligible_lower_pool(pools, close, M)
    assert n["pool_id"] == "past"


def test_5_tie_break_same_top_deterministic():
    t = datetime(2026, 6, 10, 9, 30, tzinfo=timezone.utc)
    t2 = datetime(2026, 6, 10, 9, 45, tzinfo=timezone.utc)
    pools = [_pool("b", 0.082, 0.081, t2), _pool("a", 0.082, 0.081, t)]
    n = nearest_eligible_lower_pool(pools, 0.083, M)
    assert n["pool_id"] == "a"  # sort (-top, known): same top -> earlier known wins (frozen tie-break)


def test_6_exactly_08_percent_allowed():
    close = 125.0
    top = 124.0  # (125-124)/125*100 = 0.8 exactly
    gap = gap_pct_signal_close_to_lower_top(close, top)
    assert gap == 0.8
    gate = evaluate_nearest_lower_tp_gate([_pool("x", top, 123.5, M)], close, M, 0.8)
    assert gate.allowed


def test_7_just_below_blocked():
    close = 100.0
    top = 99.2001
    gap = gap_pct_signal_close_to_lower_top(close, top)
    assert gap < 0.8
    gate = evaluate_nearest_lower_tp_gate([_pool("x", top, 99.0, M)], close, M, 0.8)
    assert gate.block_reason == REJECT_MIN_TP_NEAREST_LOWER


def test_v1_next_lower_still_skips_on_synthetic():
    fe = load_frozen_entry_module()
    close = 0.08339
    pools = [
        _pool("near", 0.08283, 0.08278, datetime(2026, 6, 10, 9, 30, tzinfo=timezone.utc)),
        _pool("far", 0.08162, 0.08146, datetime(2026, 6, 7, 1, 15, tzinfo=timezone.utc)),
    ]
    v1 = fe.next_lower(pools, close, M, fe.MIN_TP_PCT)
    assert v1["pool_id"] == "far"
