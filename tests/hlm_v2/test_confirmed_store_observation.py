"""Confirmed-store observation sequence invalidation (Phase 5b.8c)."""

from __future__ import annotations

from hlm.positions.confirmed_store import (
    confirmed_store_clear,
    confirmed_store_get_bundle,
    confirmed_store_invalidate_observation,
    confirmed_store_set_bundle,
)


def setup_function() -> None:
    confirmed_store_clear()


def test_invalidate_only_matching_observation_seq() -> None:
    key = "DOGEUSDT:live:1"
    seq_a = confirmed_store_set_bundle(key, {"freshness": "hint_only", "current_long_qty": "100"})
    confirmed_store_set_bundle(key, {"freshness": "fresh", "current_long_qty": "200"})
    assert not confirmed_store_invalidate_observation(key, seq_a)
    kept = confirmed_store_get_bundle(key)
    assert kept is not None
    assert kept.get("current_long_qty") == "200"
    seq_b = int(kept.get("observation_seq") or 0)
    assert confirmed_store_invalidate_observation(key, seq_b)
    assert confirmed_store_get_bundle(key) is None