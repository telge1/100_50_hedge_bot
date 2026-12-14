"""Confirmed-store observation sequence invalidation (Phase 5b.8c)."""

from __future__ import annotations

from hlm.positions.confirmed_store import (
    confirmed_store_clear,
    confirmed_store_get_bundle,
    confirmed_store_invalidate_observation,
    confirmed_store_remove,
    confirmed_store_set_bundle,
)


def setup_function() -> None:
    confirmed_store_clear()


def test_invalidate_only_matching_observation_seq() -> None:
    key = "DOGEUSDT:live:1"
    bundle_a: dict = {"freshness": "hint_only", "current_long_qty": "100"}
    seq_a = confirmed_store_set_bundle(key, bundle_a)
    bundle_b: dict = {"freshness": "fresh", "current_long_qty": "200"}
    confirmed_store_set_bundle(key, bundle_b)
    assert seq_a == bundle_a["observation_seq"]
    assert not confirmed_store_invalidate_observation(key, seq_a)
    kept = confirmed_store_get_bundle(key)
    assert kept is not None
    assert kept.get("current_long_qty") == "200"
    seq_b = int(kept.get("observation_seq") or 0)
    assert confirmed_store_invalidate_observation(key, seq_b)
    assert confirmed_store_get_bundle(key) is None


def test_observation_seq_aba_safe_after_remove_and_reinsert() -> None:
    key = "DOGEUSDT:live:2"
    first: dict = {"freshness": "hint_only", "qty": "1"}
    seq_a = confirmed_store_set_bundle(key, first)
    assert confirmed_store_invalidate_observation(key, seq_a)
    assert confirmed_store_get_bundle(key) is None

    second: dict = {"freshness": "fresh", "qty": "2"}
    seq_b = confirmed_store_set_bundle(key, second)
    assert seq_b > seq_a

    assert not confirmed_store_invalidate_observation(key, seq_a)
    kept = confirmed_store_get_bundle(key)
    assert kept is not None
    assert kept.get("observation_seq") == seq_b


def test_clear_does_not_reset_observation_seq_counter() -> None:
    key = "DOGEUSDT:live:3"
    b1: dict = {"freshness": "hint_only"}
    seq1 = confirmed_store_set_bundle(key, b1)
    confirmed_store_remove(key)
    confirmed_store_clear()
    b2: dict = {"freshness": "fresh"}
    seq2 = confirmed_store_set_bundle(key, b2)
    assert seq2 > seq1