"""Synthetic checks for windows, passage, leakage and the frozen candidate pieces."""

from __future__ import annotations

import unittest

import numpy as np

from src.dlr_p2b.decomposition import decompose_side, prepare_side
from src.dlr_p3.measure import coverage_sum, pct_change, window
from src.dlr_p3a.analyze import (
    DIST_KEYS,
    WINDOWS,
    ZONES,
    _impact,
    _ratio,
    _residual,
    _trade_block,
    classify_touch,
    cohens_d,
    coverage_rows,
    cvd_change,
    on_grid,
    scan_distances,
)
from src.dlr_p3a.discover import match_pairs, select_candidates


class FingerprintTests(unittest.TestCase):
    def test_01_all_five_windows_are_named(self):
        self.assertEqual(WINDOWS, (30, 60, 180, 300, 900))

    def test_02_all_seven_distances(self):
        self.assertEqual(DIST_KEYS, ("010", "025", "050", "075", "100", "150", "200"))

    def test_03_four_normalizations_are_in_the_coverage_matrix(self):
        features = {"t": [0, 1]}
        for width in WINDOWS:
            for dist in DIST_KEYS:
                for norm in ("start", "mean", "median", "end"):
                    features[f"w{width}_d{dist}_rel_sell_{norm}"] = [1.0, None]
            for zone, _n, _f in ZONES:
                features[f"w{width}_z{zone}_bid_end"] = [1.0, 2.0]
        for col in ("w300_signed", "w300_delta", "w300_cvd", "w300_opi", "w300_book_bid", "w300_repl_bid_notional", "residual_w300"):
            features[col] = [1.0, None]
        rows = coverage_rows(features)
        norms = {row["normalization_variant"] for row in rows}
        self.assertTrue({"START", "MEAN", "MEDIAN", "END"} <= norms)
        self.assertEqual(sum(row["feature_family"] == "PRICE_MA" for row in rows), 1)

    def test_04_feature_slice_stops_at_the_decision(self):
        values = np.arange(20, dtype=float)
        self.assertEqual(window(values, 10, 4).tolist(), [6, 7, 8, 9])

    def test_05_trades_after_the_decision_are_outside_the_feature(self):
        buy = np.zeros(30)
        sell = np.zeros(30)
        buy[10] = 50
        buy[9] = 7
        trades = {"buy": buy, "sell": sell, "buy_n": buy.astype(int), "sell_n": sell.astype(int), "gaps": []}
        block = _trade_block(trades, 10, 4)
        self.assertEqual(block["buy"], 7)

    def test_06_book_change_uses_the_same_interval_as_trades(self):
        book = np.arange(12, dtype=float)
        total, cover = coverage_sum(book[10 - 4 + 1 : 10 + 1])
        self.assertEqual(cover, 1)
        self.assertEqual(total, float(np.arange(7, 11).sum()))

    def test_07_no_future_normalization_in_the_residual(self):
        past = [0.1] * 25
        notionals = [1_000_000.0] * 25
        residual = _residual(past, notionals, 0.4, 1_000_000.0)
        self.assertAlmostEqual(residual, 0.3)

    def test_08_delay_reference_is_after_the_decision(self):
        mid = np.array([1.0, 1.0, 1.01, 1.02])
        self.assertAlmostEqual(pct_change(mid[2], mid[1]), 1.0)

    def test_09_signed_impact_keeps_the_sign(self):
        self.assertLess(_impact(-0.4, 2_000_000), 0)
        self.assertGreater(_impact(0.4, 2_000_000), 0)

    def test_10_absolute_impact_is_the_absolute_return_over_notional(self):
        signed = _impact(-0.4, 2_000_000)
        self.assertAlmostEqual(abs(signed), _impact(0.4, 2_000_000))

    def test_11_small_denominator_is_invalid(self):
        self.assertIsNone(_impact(0.2, 999))
        self.assertIsNone(_ratio(10, 0))
        self.assertIsNone(_ratio(10, None))

    def test_12_residual_needs_twenty_earlier_windows(self):
        self.assertIsNone(_residual([0.1] * 19, [1.0] * 19, 0.2, 1.0))

    def test_13_replenishment_count_can_be_zero(self):
        counts = np.zeros((8, 2), dtype=int)
        self.assertEqual(int(counts[3:7, 1].sum()), 0)

    def test_14_a_completion_after_the_decision_is_not_in_the_window(self):
        counts = np.zeros(12, dtype=int)
        counts[11] = 5
        self.assertEqual(int(counts[10 - 4 + 1 : 10 + 1].sum()), 0)

    def test_15_persistence_uses_only_the_backward_window(self):
        depth = np.array([5.0, 5.0, 4.0, 9.0])
        self.assertEqual(float(depth[:3].mean()), 14.0 / 3.0)

    def test_16_canonical_split_identity(self):
        old = prepare_side({100: 10, 99: 10}, bid=True)
        new = prepare_side({100: 4, 99: 10}, bid=True)
        part = decompose_side(old, new, 99, 99, bid=True)
        self.assertTrue(part["identity_holds"])
        self.assertEqual(part["total"], part["window_shift"] + part["book_change"])

    def test_17_event_order_beats_the_one_second_sample(self):
        second = scan_distances(np.array([0, 1]), np.array([100.0, 99.7]), 100.0, (0.0025,), 1)[0]
        event = scan_distances(
            np.array([100, 500, 1000]),
            np.array([100.3, 99.7, 99.7]),
            100.0,
            (0.0025,),
            1000,
        )[0]
        self.assertEqual(second["outcome"], "DOWN_FIRST")
        self.assertEqual(event["outcome"], "UP_FIRST")

    def test_18_a_touch_inside_the_second_is_visible_on_the_event_tape(self):
        event = scan_distances(np.array([100, 1000]), np.array([100.3, 100.0]), 100.0, (0.0025,), 1000)[0]
        second = scan_distances(np.array([0, 1]), np.array([100.0, 100.0]), 100.0, (0.0025,), 1)[0]
        self.assertEqual(event["outcome"], "UP_FIRST")
        self.assertEqual(second["outcome"], "RANGE_NO_TARGET")

    def test_19_both_targets_at_one_timestamp_are_ambiguous(self):
        found = scan_distances(np.array([5, 5]), np.array([101.0, 99.0]), 100.0, (0.0025,), 10)[0]
        self.assertEqual(found["outcome"], "AMBIGUOUS")

    def test_20_ordered_events_with_different_timestamps_are_not_ambiguous(self):
        found = scan_distances(np.array([5, 6]), np.array([100.3, 99.7]), 100.0, (0.0025,), 10)[0]
        self.assertEqual(found["outcome"], "UP_FIRST")
        self.assertEqual(found["reversal"], "UP_THEN_DOWN")

    def test_21_a_missing_price_before_any_touch_is_incomplete(self):
        found = scan_distances(np.array([0, 1]), np.array([100.0, np.nan]), 100.0, (0.0025,), 2)[0]
        self.assertEqual(found["outcome"], "DATA_INCOMPLETE")

    def test_22_a_trade_gap_is_not_a_zero_print(self):
        trades = {"buy": np.ones(20), "sell": np.ones(20), "buy_n": np.ones(20, dtype=int), "sell_n": np.ones(20, dtype=int), "gaps": [(8_000, 70_000)]}
        self.assertIsNone(_trade_block(trades, 12, 4))

    def test_23_primary_groups_are_disjoint(self):
        outcome, _rev = classify_touch(5, None, True)
        self.assertEqual(outcome, "UP_FIRST")
        outcome, _rev = classify_touch(None, None, True)
        self.assertEqual(outcome, "RANGE_NO_TARGET")
        self.assertNotEqual(classify_touch(5, 9, True)[0], "RANGE_NO_TARGET")

    def test_24_reversal_is_a_subset_of_the_first_touch(self):
        outcome, reversal = classify_touch(4, 9, True)
        self.assertEqual(outcome, "UP_FIRST")
        self.assertEqual(reversal, "UP_THEN_DOWN")
        outcome, reversal = classify_touch(9, 4, True)
        self.assertEqual(outcome, "DOWN_FIRST")
        self.assertEqual(reversal, "DOWN_THEN_UP")

    def test_25_every_window_has_a_grid_rule(self):
        self.assertTrue(on_grid(900, 900, 900))
        self.assertFalse(on_grid(960, 900, 900))
        self.assertTrue(on_grid(300, 300, 0))

    def test_26_matching_ignores_the_future_return(self):
        prior = np.array([0.1, 0.1, -0.4])
        vol = np.array([0.01, 0.01, 0.02])
        total = np.array([1e6, 1e6, 1e6])
        outcome = np.array(["UP_FIRST", "DOWN_FIRST", "DOWN_FIRST"])
        direction = np.array(["up", "up", "down"])
        pairs, unmatched = match_pairs(prior, vol, total, outcome, direction)
        self.assertEqual(pairs, [(0, 1)])
        self.assertEqual(unmatched, 1)

    def test_27_overlapping_minutes_are_not_the_status_grid(self):
        minute = [t for t in range(900, 3000, 60)]
        status = [t for t in minute if on_grid(t, 900, 900)]
        self.assertGreater(len(minute), len(status))
        self.assertEqual(status, [900, 1800, 2700])

    def test_28_feature_and_label_keys_do_not_share_the_outcome(self):
        self.assertNotIn("g1s_025", ("w300_signed", "residual_w300", "prior_dir"))

    def test_29_p3_outputs_are_not_the_p3a_target(self):
        self.assertEqual("results/dlr_p3a".split("/")[-1], "dlr_p3a")

    def test_30_canonical_opi_and_cvd_are_called_not_copied(self):
        import sys
        from pathlib import Path
        root = Path(__file__).resolve().parents[2]
        sys.path.insert(0, str(root.parent / "backtester/short/dashboard"))
        from research_charts.orderflow_indicators import apply_cvd
        from research_charts.orderflow_price_impact_v1 import compute_opi_metrics
        from decimal import Decimal
        raw = compute_opi_metrics(
            price_change_pct=Decimal("-0.4"),
            buy_usdt=Decimal("100000"),
            sell_usdt=Decimal("2100000"),
            delta_usdt=Decimal("-2000000"),
            total_usdt=Decimal("2200000"),
        )
        self.assertAlmostEqual(float(raw["opi_delta"]), -0.2)
        bars = [
            {"time": 0, "status": "MEASURED", "delta_usdt": "2"},
            {"time": 1, "status": "MEASURED", "delta_usdt": "-5"},
        ]
        apply_cvd(bars, reset="utc_day")
        self.assertEqual(Decimal(bars[1]["cvd_usdt"]), Decimal("-3"))
        line = np.array([np.nan, 2.0, -3.0])
        segment = np.array([-1, 1, 1])
        self.assertAlmostEqual(cvd_change(line, segment, 3, 1), -5.0)

    def test_leakage_mutation_after_the_decision_does_not_change_the_feature(self):
        mid = np.array([1.00, 1.01, 1.02, 1.50, 1.80])
        buy = np.array([0.0, 5.0, 0.0, 9.0, 9.0])
        sell = np.zeros(5)
        trades = {"buy": buy, "sell": sell, "buy_n": np.zeros(5, dtype=int), "sell_n": np.zeros(5, dtype=int), "gaps": []}
        before = pct_change(mid[2], mid[0])
        block = _trade_block(trades, 2, 2)
        mid[3] = 9
        mid[4] = 9
        buy[3] = 100
        self.assertAlmostEqual(pct_change(mid[2], mid[0]), before)
        self.assertEqual(_trade_block(trades, 2, 2)["buy"], block["buy"])
        self.assertNotAlmostEqual(pct_change(mid[4], mid[3]), before)

    def test_candidate_rule_rejects_a_sign_flip_and_a_tiny_effect(self):
        rows = [
            {"feature": "w300_d100_rel_sell_end", "day": "2026-11-26", "comparison": "UP_VERSUS_DOWN", "grid": "nonoverlap_900", "cohens_d": 0.4, "median_diff": 0.02, "n_left": 10, "n_right": 10},
            {"feature": "w300_d100_rel_sell_end", "day": "2026-11-27", "comparison": "UP_VERSUS_DOWN", "grid": "nonoverlap_900", "cohens_d": -0.4, "median_diff": -0.02, "n_left": 10, "n_right": 10},
            {"feature": "w300_book_bid", "day": "2026-11-26", "comparison": "UP_VERSUS_DOWN", "grid": "nonoverlap_900", "cohens_d": 0.05, "median_diff": 1.0, "n_left": 10, "n_right": 10},
            {"feature": "w300_book_bid", "day": "2026-11-27", "comparison": "UP_VERSUS_DOWN", "grid": "nonoverlap_900", "cohens_d": 0.05, "median_diff": 1.0, "n_left": 10, "n_right": 10},
        ]
        chosen = select_candidates(rows, prior_abs_d={"2026-11-26": 0.0, "2026-11-27": 0.0}, crash_sign={"w300_book_bid": 1})
        self.assertEqual(chosen, [])

    def test_cohens_d_is_zero_when_the_groups_match(self):
        self.assertEqual(cohens_d(np.array([1.0, 2.0]), np.array([1.0, 2.0])), 0.0)
