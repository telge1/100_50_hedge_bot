"""Technical tests for DLR-P5A (no network when cache present)."""

from __future__ import annotations

import unittest
from pathlib import Path

import numpy as np

from src.dlr_p4.outcomes import primary_grid
from src.dlr_p5a.candles import DayCandles, audit_day
from src.dlr_p5a.features import feature_row, last_closed_open

ROOT = Path(__file__).resolve().parents[2]


class CandleFeatureTests(unittest.TestCase):
    def test_last_closed_open(self):
        open_sec = np.array([0, 60, 120, 180], dtype=int)
        self.assertEqual(last_closed_open(open_sec, 180), 120)
        self.assertEqual(last_closed_open(open_sec, 179), 60)

    def test_feature_no_future_bar(self):
        open_sec = np.arange(0, 3600, 60)
        n = open_sec.size
        bars = DayCandles(
            open_time=open_sec.astype("datetime64[s]"),
            close_time=(open_sec + 60).astype("datetime64[s]"),
            open_=np.linspace(1.0, 1.1, n),
            high=np.linspace(1.01, 1.11, n),
            low=np.linspace(0.99, 1.09, n),
            close=np.linspace(1.0, 1.1, n),
            is_closed=np.ones(n, dtype=bool),
        )
        t = 900
        row = feature_row(bars, t)
        before = dict(row)
        bars.high[-1] = bars.high[-1] * 2
        after = feature_row(bars, t)
        for key in before:
            self.assertEqual(before[key], after[key])

    def test_primary_grid_rule(self):
        self.assertTrue(primary_grid(1800))
        self.assertFalse(primary_grid(1810))


class AuditTests(unittest.TestCase):
    def test_complete_day_detection(self):
        open_sec = np.arange(0, 1440 * 60, 60)
        n = open_sec.size
        bars = DayCandles(
            open_time=open_sec.astype("datetime64[s]"),
            close_time=(open_sec + 60).astype("datetime64[s]"),
            open_=np.ones(n),
            high=np.ones(n) * 1.01,
            low=np.ones(n) * 0.99,
            close=np.ones(n),
            is_closed=np.ones(n, dtype=bool),
        )
        row = audit_day(bars, "2026-11-06")
        self.assertTrue(row["complete_day"])


if __name__ == "__main__":
    unittest.main()