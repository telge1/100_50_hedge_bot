"""Synthetic clocks for the 15-minute market-state measures."""

from __future__ import annotations

import unittest

import numpy as np

from src.dlr_p2b.decomposition import decompose_side, prepare_side
from src.dlr_p3.measure import (
    bucket,
    coverage_sum,
    first_passage,
    hypothesis_flags,
    impact_efficiency,
    relative_pressure,
    window,
)


class WindowTests(unittest.TestCase):
    def test_observation_excludes_the_decision_second(self):
        values = np.arange(10, dtype=float)
        segment = window(values, 6, 3)
        self.assertEqual(segment.tolist(), [3, 4, 5])

    def test_missing_book_is_not_zero(self):
        segment = np.array([1.0, np.nan, 2.0])
        total, cover = coverage_sum(segment)
        self.assertIsNone(total)
        self.assertLess(cover, 1)

    def test_relative_pressure_and_zero_denominator(self):
        self.assertAlmostEqual(relative_pressure(2_000_000, 5_000_000), 0.4)
        self.assertIsNone(relative_pressure(10, None))
        self.assertIsNone(relative_pressure(10, 0))

    def test_efficiency_is_zero_when_price_does_not_move(self):
        self.assertEqual(impact_efficiency(0.0, 2_000_000), 0.0)
        self.assertIsNone(impact_efficiency(1.0, 0.0))
        self.assertIsNone(impact_efficiency(1.0, 999))

    def test_stable_sell_pressure_is_not_a_reversal_by_itself(self):
        flags = hypothesis_flags({
            "prior_dir": "down",
            "bucket_rel_sell": "HIGH",
            "bucket_down_impact": "LOW",
            "bucket_rel_buy": "NORMAL",
            "bucket_up_impact": "NORMAL",
            "bucket_sell_eff": "LOW",
            "bucket_buy_eff": "NORMAL",
            "bid_replenishment": False,
            "ask_resistance_down": False,
            "future_return": -1.0,
        })
        self.assertTrue(flags["H1-B"])
        self.assertNotIn("future_return", flags)

    def test_future_is_flat_after_the_observation(self):
        prices = np.array([0.05, 0.051, 0.051, 0.051])
        # Decision at index 1. The move 0.05 -> 0.051 is the observation.
        found = first_passage(np.arange(1, 4), prices[1:], 0.051, 0.005, 3)
        self.assertEqual(found["outcome"], "NEITHER_REACHED")

    def test_upper_then_lower_keeps_time_order(self):
        times = np.array([0, 10, 20])
        prices = np.array([1.0, 1.006, 0.99])
        found = first_passage(times, prices, 1.0, 0.005, 20)
        self.assertEqual(found["outcome"], "UPPER_FIRST")
        self.assertEqual(found["touch_time"], 10)

    def test_lower_first_and_same_timestamp_is_ambiguous(self):
        lower = first_passage(np.array([0, 5]), np.array([1.0, 0.99]), 1.0, 0.005, 5)
        self.assertEqual(lower["outcome"], "LOWER_FIRST")
        ambiguous = first_passage(np.array([0, 5, 5]), np.array([1.0, 1.01, 0.99]), 1.0, 0.005, 5)
        self.assertEqual(ambiguous["outcome"], "AMBIGUOUS")

    def test_incomplete_path_is_not_a_zero_move(self):
        found = first_passage(np.array([0, 1]), np.array([1.0, np.nan]), 1.0, 0.005, 2)
        self.assertEqual(found["outcome"], "DATA_INCOMPLETE")

    def test_window_shift_alone_has_zero_book_change(self):
        levels = {58_000: 100, 57_900: 50}
        part = decompose_side(
            prepare_side(levels, bid=True),
            prepare_side(dict(levels), bid=True),
            57_950,
            57_900,
            bid=True,
        )
        self.assertTrue(part["complete"])
        self.assertEqual(part["book_change"], 0)
        self.assertEqual(part["total"], part["window_shift"])
        self.assertNotEqual(part["window_shift"], 0)

    def test_causal_bucket_ignores_the_current_point(self):
        past = [1.0] * 60
        self.assertEqual(bucket(past, 1.0), "LOW")
        self.assertEqual(bucket(past[:59], 100.0), "INSUFFICIENT_CALIBRATION_HISTORY")

    def test_delay_reference_is_after_the_observation(self):
        mid = np.full(20, 0.05)
        mid[5] = 0.05
        mid[6:] = 0.051
        # Observation ends at t=5. Delay 1 uses index 6 as the reference.
        reference = float(mid[6])
        found = first_passage(np.arange(6, 16), mid[6:16], reference, 0.005, 15)
        self.assertEqual(found["outcome"], "NEITHER_REACHED")
        self.assertNotEqual(float(mid[5]), reference)


if __name__ == "__main__":
    unittest.main()
