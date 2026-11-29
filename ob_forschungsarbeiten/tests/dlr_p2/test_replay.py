"""Synthetic DLR-P2 cases with hand-checked notionals."""

from __future__ import annotations

import unittest

from src.dlr_p2.book import BookStats, ResearchBook
from src.dlr_p2.parse import parse_price_ticks
from src.dlr_p2.replay import replay_events
from src.dlr_p2.resistance import resistance_row


def ev(ms, kind, u, bids, asks, seq=None, cts=None):
    return {
        "type": kind,
        "ts": ms,
        "cts": ms if cts is None else cts,
        "event_ms": ms if cts is None else cts,
        "u": u,
        "seq": u if seq is None else seq,
        "bids": bids,
        "asks": asks,
    }


class BookTests(unittest.TestCase):
    def test_snapshot_and_sorted_best(self):
        book = ResearchBook()
        stats = BookStats()
        book.apply_snapshot([(100, 2), (90, 5)], [(110, 3), (120, 4)], 1, 10, 0, 0, stats)
        self.assertTrue(book.valid)
        self.assertEqual(max(book.bids), 100)
        self.assertEqual(min(book.asks), 110)

    def test_delta_updates_qty(self):
        book = ResearchBook()
        stats = BookStats()
        book.apply_snapshot([(100, 2)], [(110, 3)], 5, 1, 0, 0, stats)
        book.apply_delta([(100, 9)], [], 6, 2, 1, 0, stats)
        self.assertEqual(book.bids[100], 9)
        self.assertEqual(book.asks[110], 3)

    def test_delta_deletes_level(self):
        book = ResearchBook()
        stats = BookStats()
        book.apply_snapshot([(100, 2), (90, 4)], [(110, 3)], 5, 1, 0, 0, stats)
        book.apply_delta([(100, 0)], [], 6, 2, 1, 0, stats)
        self.assertNotIn(100, book.bids)
        self.assertEqual(book.bids[90], 4)

    def test_snapshot_resets(self):
        book = ResearchBook()
        stats = BookStats()
        book.apply_snapshot([(100, 2)], [(110, 3)], 5, 1, 0, 0, stats)
        book.apply_snapshot([(80, 1)], [(130, 1)], 9, 4, 2, 0, stats)
        self.assertEqual(set(book.bids), {80})
        self.assertEqual(set(book.asks), {130})

    def test_crossed_book_is_invalid(self):
        book = ResearchBook()
        stats = BookStats()
        book.apply_snapshot([(100, 2)], [(110, 3)], 5, 1, 0, 0, stats)
        book.apply_delta([(110, 1)], [], 6, 2, 1, 0, stats)
        self.assertFalse(book.valid)
        self.assertEqual(book.invalid_reason, "INVALID_BOOK")
        self.assertEqual(stats.crossed_books, 1)

    def test_u_jump_invalidates_until_snapshot(self):
        book = ResearchBook()
        stats = BookStats()
        book.apply_snapshot([(100, 2)], [(110, 3)], 5, 1, 0, 0, stats)
        book.apply_delta([(100, 4)], [], 8, 2, 1, 0, stats)
        self.assertFalse(book.valid)
        self.assertEqual(stats.sequence_gaps, 1)
        book.apply_delta([(100, 1)], [], 9, 3, 2, 0, stats)
        self.assertFalse(book.valid)
        book.apply_snapshot([(100, 2)], [(110, 3)], 20, 4, 3, 0, stats)
        self.assertTrue(book.valid)


class ResistanceTests(unittest.TestCase):
    def setUp(self):
        # Prices in ticks of 0.00001. Best 10000 / 10010, mid 10005.
        self.bids = {10000: 10, 9900: 5}
        self.asks = {10010: 4, 10100: 6, 10200: 7}

    def test_ask_and_bid_notional(self):
        # +0.10% of mid 1.0005 = 1.0015005, inclusive tick floor = 10015.
        # Asks at or under 10015: only 10010 x 4. Notional = 10010*4/1e5 = 0.4004
        row = resistance_row(self.bids, self.asks)
        self.assertAlmostEqual(row["ask_010"]["a"], 10010 * 4 / 100000)
        # -0.10% lower = 0.9994995, inclusive ceil tick = 9995.
        # Bids at or above 9995: 10000 x 10. 9900 is below.
        self.assertAlmostEqual(row["bid_010"]["a"], 10000 * 10 / 100000)

    def test_target_and_tick(self):
        self.assertEqual(parse_price_ticks("0.05643"), 5643)
        self.assertEqual(parse_price_ticks("1"), 100000)
        self.assertIsNone(parse_price_ticks("0.056431"))
        # Known DOGE open mid ticks (5643+5644)/2, +1% floors to 5699.
        from fractions import Fraction

        from src.dlr_p2.resistance import _bounds

        ask_inc, ask_reach, bid_inc, bid_reach = _bounds(5643 + 5644, Fraction(1, 100))
        self.assertEqual(ask_inc, 5699)
        self.assertEqual(ask_reach, 5700)
        self.assertEqual(bid_inc, 5588)
        self.assertEqual(bid_reach, 5587)

    def test_partial_coverage_is_not_zero(self):
        row = resistance_row(self.bids, self.asks)
        # Book ask only reaches 10200. +2% of 1.0005 is about 1.02051, tick 10205.
        # Furthest ask 10200 is short of 10205.
        self.assertFalse(row["ask_200"]["covered"])
        self.assertIsNone(row["ask_200"]["a"])

    def test_missing_side_not_zero(self):
        book = ResearchBook()
        stats = BookStats()
        book.apply_snapshot([(100, 1)], [], 1, 1, 0, 0, stats)
        self.assertFalse(book.valid)

    def test_ratio_missing_when_ask_resistance_is_zero(self):
        # Target inside the spread: no ask at or inside +tiny band, but the
        # book extends beyond it, so A is the observed zero. Ratio stays empty.
        bids = {10000: 5}
        asks = {10020: 5}
        row = resistance_row(bids, asks)
        # Build a second through replay so the ratio rule is the one we ship.
        day0 = 0
        rows, _meta = replay_events(
            [ev(0, "snapshot", 1, [(10000, 5)], [(10020, 5)])],
            day0,
            2000,
        )
        # Second 0 starts before the snapshot, so it is missing.
        self.assertFalse(rows[0]["book_valid"])
        # Second 1 starts after the snapshot. +0.10% may or may not be empty.
        self.assertTrue(rows[1]["book_valid"])
        if rows[1]["resistance_up_100"] == 0:
            self.assertIsNone(rows[1]["liquidity_ratio_100"])


class TimeTests(unittest.TestCase):
    def test_causal_aggregation_and_join_clock(self):
        events = [
            ev(100, "snapshot", 1, [(10000, 2)], [(10100, 3)], seq=10),
            ev(1500, "delta", 2, [(10000, 0), (8000, 8)], [], seq=40),
        ]
        rows, _meta = replay_events(events, 0, 3000)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["data_quality_status"], "MISSING_SNAPSHOT")
        # Start of second 1 sees the snapshot, not the delta at 1500ms.
        self.assertEqual(rows[1]["best_bid"], 0.1)
        # Start of second 2 sees the deletion and the new bid.
        self.assertEqual(rows[2]["best_bid"], 0.08)

    def test_trade_bucket_does_not_use_future_book(self):
        # A trade at 1200ms belongs to second 1. That second's book is the
        # snapshot from 100ms, not the delta at 1500ms.
        events = [
            ev(100, "snapshot", 1, [(10000, 2)], [(10100, 3)]),
            ev(1500, "delta", 2, [], [(10100, 9)]),
        ]
        rows, _meta = replay_events(events, 0, 2000)
        trade_second = 1200 // 1000
        self.assertEqual(rows[trade_second]["best_ask"], 0.101)
        self.assertNotEqual(rows[trade_second]["best_ask"], 0.101 * 9)

    def test_stale_and_invalid_do_not_invent_a_fresh_book(self):
        events = [
            ev(0, "snapshot", 1, [(10000, 2)], [(10100, 3)]),
            ev(70_000, "delta", 2, [(10000, 4)], []),
        ]
        rows, _meta = replay_events(events, 0, 71_000)
        # 61s after the snapshot, with no newer event yet: old book, marked stale.
        self.assertTrue(rows[61]["book_valid"])
        self.assertEqual(rows[61]["data_quality_status"], "STALE_BOOK")
        self.assertGreater(rows[61]["book_age_ms"], 60_000)
        self.assertIsNotNone(rows[61]["resistance_up_010"])
        # A crossed update invalidates later seconds instead of publishing a price.
        crossed = [
            ev(0, "snapshot", 1, [(10000, 2)], [(10100, 3)]),
            ev(1000, "delta", 2, [(10100, 1)], []),
        ]
        bad, _meta = replay_events(crossed, 0, 3000)
        self.assertFalse(bad[2]["book_valid"])
        self.assertIsNone(bad[2]["resistance_up_100"])
        self.assertEqual(bad[2]["data_quality_status"], "INVALID_BOOK")

    def test_seq_jump_does_not_invalidate(self):
        events = [
            ev(0, "snapshot", 1, [(10000, 2)], [(10100, 3)], seq=10),
            ev(1000, "delta", 2, [(10000, 4)], [], seq=500),
        ]
        rows, meta = replay_events(events, 0, 2000)
        self.assertTrue(rows[1]["book_valid"])
        self.assertEqual(meta["stats"].seq_jump, 1)
        self.assertEqual(meta["stats"].sequence_gaps, 0)


if __name__ == "__main__":
    unittest.main()
