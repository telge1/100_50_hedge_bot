"""Causality rules. The price moves only while the event is forming, then stops."""

from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

import numpy as np

from src.dlr_p2c.causal import (
    concurrent_return,
    direction,
    forward_first_eligible,
    future_return,
    original_p2b_return,
    price_context,
    stable_group,
    summarize,
)


class CausalTests(unittest.TestCase):
    def setUp(self):
        self.mid = np.full(40, 0.05000)
        self.mid[10] = 0.05000
        self.mid[11] = 0.05010
        self.mid[12:] = 0.05010

    def test_interval_and_no_future_in_the_base(self):
        self.assertAlmostEqual(concurrent_return(self.mid, 10), (0.05010 / 0.05000 - 1) * 100)
        self.assertEqual(future_return(self.mid, 11, 5, 0), 0.0)
        self.assertNotEqual(original_p2b_return(self.mid, 10, 5), 0.0)

    def test_delay_does_not_keep_the_concurrent_move(self):
        self.assertEqual(future_return(self.mid, 11, 5, 1), 0.0)
        self.assertEqual(future_return(self.mid, 11, 5, 5), 0.0)

    def test_missing_future_is_invalid_not_zero(self):
        self.assertIsNone(future_return(self.mid, 11, 100, 0))
        self.assertEqual(direction(None), "invalid")
        stats = summarize([None], "down")
        self.assertEqual(stats["n_invalid"], 1)
        self.assertEqual(stats["n_hits"], 0)
        self.assertIsNone(stats["hit_rate"])

    def test_flat_is_not_a_hit(self):
        stats = summarize([0.0, -0.1], "down")
        self.assertEqual(stats["n_flat"], 1)
        self.assertEqual(stats["n_hits"], 1)
        self.assertAlmostEqual(stats["hit_rate"], 0.5)

    def test_forward_decluster_does_not_pick_the_later_larger_event(self):
        # Times are already in knowledge order. The first is kept even if a
        # later one would have been larger. Magnitude is not an input.
        flags = forward_first_eligible([10, 20, 70], 60)
        self.assertEqual(flags, [True, False, True])

    def test_cross_category_same_time_keeps_only_the_first_listed(self):
        flags = forward_first_eligible([15, 15, 15], 60)
        self.assertEqual(flags, [True, False, False])

    def test_stable_groups_and_context_use_only_the_past(self):
        self.assertEqual(stable_group(0.0), "unchanged")
        self.assertEqual(stable_group(1.0), "at_most_1_tick")
        self.assertEqual(stable_group(2.0), "at_most_2_ticks")
        self.assertIsNone(stable_group(3.0))
        path = np.full(30, 0.05)
        self.assertEqual(price_context(path, 20), "FLAT_PRICE_CONTEXT")

    def test_p2b_formula_is_the_old_one_and_not_silently_rewritten(self):
        old = original_p2b_return(self.mid, 10, 5)
        corrected = future_return(self.mid, 11, 5, 0)
        self.assertGreater(old, 0)
        self.assertEqual(corrected, 0.0)

    def test_stale_book_is_invalid(self):
        stale = self.mid.copy()
        stale[16] = np.nan
        self.assertIsNone(future_return(stale, 11, 5, 0))

    def test_frozen_config_bytes_match_the_recorded_hash(self):
        root = Path(__file__).resolve().parents[2]
        config = (root / "configs/dlr_p2c_frozen_replication_config.json").read_bytes()
        recorded = json.loads((root / "results/dlr_p2c/threshold_freeze_audit.json").read_text(encoding="utf-8"))
        actual = hashlib.sha256(config).hexdigest()
        self.assertEqual(actual, "f67dd60402ba18378bed47f12106012ab58a510db8709955e1e7fd249f2a8161")
        self.assertEqual(actual, recorded["sha256"])

    def test_saved_reproduction_matches_the_p2b_export(self):
        root = Path(__file__).resolve().parents[2]
        audit = json.loads((root / "results/dlr_p2c/causality_audit.json").read_text(encoding="utf-8"))
        self.assertEqual(audit["reproduction"]["events"], 75)
        self.assertEqual(audit["reproduction"]["max_abs_diff_vs_p2b_csv"], 0.0)
        self.assertTrue(audit["reproduction"]["p2b_returns_reproduced"])


if __name__ == "__main__":
    unittest.main()
