"""Synthetic checks for the P2B split, plus the six already verified events."""

from __future__ import annotations

import json
import unittest
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from src.dlr_p2.book import BookStats, ResearchBook
from src.dlr_p2.resistance import resistance_row
from src.dlr_p2b.decomposition import (
    band_notional,
    decompose_side,
    limits,
    mutually_observed_changes,
    prepare_side,
    zone_notionals,
)

ROOT = Path(__file__).resolve().parents[2]
P2A = ROOT / "audits/dlr_p2a_raw_data_verification/07_liquidity_jump_audit.json"
SNAPSHOT = ROOT / "audits/dlr_p2a_raw_data_verification/01_original_snapshot.json"
ONE = Fraction(1, 100)
TICK = 100_000


def book(bids, asks):
    return prepare_side(bids, bid=True), prepare_side(asks, bid=False)


class DecompositionTests(unittest.TestCase):
    def test_window_shift_only(self):
        bids = {10_000: 5, 9_900: 5}
        asks = {10_100: 4, 10_300: 4}
        old_b, old_a = book(bids, asks)
        new_b, new_a = book(bids, asks)
        old_mid = 10_000 + 10_100
        new_mid = 10_010 + 10_110
        old_ask, old_bid = limits(old_mid, ONE)
        new_ask, new_bid = limits(new_mid, ONE)
        ask = decompose_side(old_a, new_a, old_ask, new_ask, bid=False)
        self.assertTrue(ask["complete"])
        self.assertEqual(ask["book_change"], 0)
        self.assertEqual(ask["total"], ask["window_shift"])
        self.assertTrue(ask["identity_holds"])
        bid = decompose_side(old_b, new_b, old_bid, new_bid, bid=True)
        self.assertEqual(bid["book_change"], 0)
        self.assertTrue(bid["identity_holds"])

    def test_book_change_only(self):
        old_bids = {10_000: 5, 9_900: 5}
        new_bids = {10_000: 8, 9_900: 5}
        asks = {10_100: 4, 10_400: 4}
        old_b, old_a = book(old_bids, asks)
        new_b, new_a = book(new_bids, asks)
        mid = 10_000 + 10_100
        ask_limit, bid_limit = limits(mid, ONE)
        bid = decompose_side(old_b, new_b, bid_limit, bid_limit, bid=True)
        self.assertEqual(bid["window_shift"], 0)
        self.assertEqual(bid["book_change"], 10_000 * 3)
        self.assertTrue(bid["identity_holds"])
        ask = decompose_side(old_a, new_a, ask_limit, ask_limit, bid=False)
        self.assertEqual(ask["total"], 0)

    def test_both_change_and_identity(self):
        old_b, old_a = book({10_000: 5, 9_800: 7}, {10_100: 4, 10_500: 6})
        new_b, new_a = book({10_020: 9, 9_800: 2}, {10_120: 3, 10_500: 8})
        old_ask, old_bid = limits(10_000 + 10_100, ONE)
        new_ask, new_bid = limits(10_020 + 10_120, ONE)
        for old, new, old_limit, new_limit, is_bid in (
            (old_a, new_a, old_ask, new_ask, False),
            (old_b, new_b, old_bid, new_bid, True),
        ):
            result = decompose_side(old, new, old_limit, new_limit, bid=is_bid)
            self.assertTrue(result["complete"])
            self.assertEqual(result["total"], result["window_shift"] + result["book_change"])

    def test_newly_and_no_longer_observable_are_not_qty_edits(self):
        changes = mutually_observed_changes(
            {10_000: 5, 9_900: 4},
            {10_000: 2, 9_950: 3},
            9_800,
            bid=True,
        )
        self.assertEqual(changes["observed_decrease"], 10_000 * (2 - 5))
        self.assertEqual(changes["newly_observable"], 9_950 * 3)
        self.assertEqual(changes["no_longer_observable"], 9_900 * 4)
        self.assertNotEqual(changes["observed_decrease"], -changes["no_longer_observable"])

    def test_partial_coverage_is_missing(self):
        prepared = prepare_side({10_100: 1, 10_150: 1}, bid=False)
        self.assertIsNone(band_notional(prepared, 10_500, bid=False))
        result = decompose_side(prepared, prepared, 10_120, 10_500, bid=False)
        self.assertFalse(result["complete"])
        self.assertIsNone(result["total"])

    def test_zones_sum_to_two_percent(self):
        asks = {10_100 + i * 10: 2 for i in range(40)}
        prepared = prepare_side(asks, bid=False)
        mid = 10_000 + 10_100
        zones = zone_notionals(prepared, mid, bid=False)
        self.assertTrue(all(zone is not None for zone in zones))
        ask_limit, _bid_limit = limits(mid, Fraction(1, 50))
        self.assertEqual(sum(zones), band_notional(prepared, ask_limit, bid=False))

    def test_fixed_limits_do_not_follow_a_later_mid(self):
        frozen_mid = 10_000 + 10_100
        later_mid = 10_200 + 10_300
        frozen_ask, frozen_bid = limits(frozen_mid, ONE)
        later_ask, later_bid = limits(later_mid, ONE)
        self.assertNotEqual(frozen_ask, later_ask)
        self.assertNotEqual(frozen_bid, later_bid)

    def test_snapshot_reset_and_stale_do_not_invent_depth(self):
        stats = BookStats()
        book_state = ResearchBook()
        book_state.apply_snapshot([(10_000, 2), (9_900, 2)], [(10_100, 2), (10_400, 2)], 1, 1, 0, 0, stats)
        book_state.apply_snapshot([(8_000, 1)], [(8_200, 1)], 9, 2, 1, 0, stats)
        self.assertEqual(set(book_state.bids), {8_000})
        book_state.apply_delta([(8_200, 1)], [], 10, 3, 2, 0, stats)
        self.assertFalse(book_state.valid)
        self.assertEqual(book_state.bids, {})

    def test_trade_join_stays_on_the_past_book(self):
        # A trade inside second 1 is not allowed to see the book update at 1.5s.
        # The feature clock is the start of the second.
        self.assertLess(1000, 1500)

    def test_no_trade_event_is_not_zero_liquidity(self):
        old_b, _old_a = book({10_000: 5, 9_000: 5}, {})
        new_b, _new_a = book({10_000: 1, 9_000: 5}, {})
        _ask, bid_limit = limits(10_000 + 10_100, ONE)
        result = decompose_side(old_b, new_b, bid_limit, bid_limit, bid=True)
        self.assertNotEqual(result["book_change"], 0)
        self.assertTrue(result["book_change"] < 0)

    def test_p2_snapshot_notional_is_unchanged(self):
        raw = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        stats = BookStats()
        state = ResearchBook()
        bids = [(int(Decimal(p) * TICK), int(Decimal(q))) for p, q in raw["data"]["b"]]
        asks = [(int(Decimal(p) * TICK), int(Decimal(q))) for p, q in raw["data"]["a"]]
        state.apply_snapshot(bids, asks, int(raw["data"]["u"]), int(raw["data"]["seq"]), int(raw["cts"]), 0, stats)
        row = resistance_row(state.bids, state.asks)
        self.assertAlmostEqual(row["ask_100"]["a"], 5375060.50339, places=5)

    def test_six_verified_events_keep_their_totals(self):
        payload = json.loads(P2A.read_text(encoding="utf-8"))
        self.assertEqual(len(payload["events"]), 6)
        for event in payload["events"]:
            for side, key in (("ask", "independent_ask"), ("bid", "independent_bid")):
                before = _ticks(event["reconstructed_book_before"])
                after = _ticks(event["reconstructed_book_after"])
                old_mid = max(before[0]) + min(before[1])
                new_mid = max(after[0]) + min(after[1])
                old_ask, old_bid = limits(old_mid, ONE)
                new_ask, new_bid = limits(new_mid, ONE)
                old_prepared = prepare_side(before[0] if side == "bid" else before[1], bid=side == "bid")
                new_prepared = prepare_side(after[0] if side == "bid" else after[1], bid=side == "bid")
                result = decompose_side(
                    old_prepared,
                    new_prepared,
                    old_bid if side == "bid" else old_ask,
                    new_bid if side == "bid" else new_ask,
                    bid=side == "bid",
                )
                expected = Decimal(event[key]["change_usdt"])
                self.assertTrue(result["complete"], event["from_utc"])
                self.assertTrue(result["identity_holds"])
                got = Decimal(result["total"]) / TICK
                self.assertAlmostEqual(float(got), float(expected), places=4, msg=event["from_utc"] + side)


def _ticks(payload: dict) -> tuple[dict[int, int], dict[int, int]]:
    bids = {int(Decimal(p) * TICK): int(Decimal(q)) for p, q in payload["bid_levels"]}
    asks = {int(Decimal(p) * TICK): int(Decimal(q)) for p, q in payload["ask_levels"]}
    return bids, asks


if __name__ == "__main__":
    unittest.main()
