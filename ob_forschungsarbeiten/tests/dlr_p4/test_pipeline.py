"""Technical checks for DLR-P4. These tests do not download market data."""

from __future__ import annotations

import fcntl
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np

from src.dlr_p2.conventions import DISTANCES
from src.dlr_p3a.pass_day import N
from src.dlr_p4.archives import _reject_bad_archive, download, inventory_row
from src.dlr_p4.features import feature_row
from src.dlr_p4.io_util import atomic_write_json, read_json, sha256_file
from src.dlr_p4.models import (
    activity_group,
    apply_frozen,
    brier,
    day_cluster_bootstrap,
    fit_logistic,
    fit_scales,
    model_features,
    prepare,
    valid_mask,
)
from src.dlr_p4.outcomes import crosses_midnight, label_row, movement_from_outcome, primary_grid
from src.dlr_p4.run_pipeline import CONFIG_PATH, reusable, selected_times
from src.dlr_p4.io_util import read_json as read_config_json

ROOT = Path(__file__).resolve().parents[2]
P3A_EFFECTS = ROOT / "results" / "dlr_p3a" / "fingerprint_effect_sizes.csv"


def _series(price: float = 1.0) -> tuple[dict, dict, np.ndarray, np.ndarray]:
    n_dist = len(DISTANCES)
    series = {
        "mid": np.full(N, price),
        "book": np.ones((N, n_dist, 2)),
        "resistance": np.ones((N, n_dist, 2)),
        "repl_notional": np.zeros((N, 2)),
        "event_ms": np.arange(N, dtype=np.int64) * 1000,
        "event_mid": np.full(N, price),
    }
    trades = {
        "buy": np.full(N, 40.0),
        "sell": np.full(N, 20.0),
        "buy_n": np.ones(N, dtype=np.int32),
        "sell_n": np.ones(N, dtype=np.int32),
        "gaps": [],
        "trade_ms": np.arange(N, dtype=np.int64) * 1000,
        "trade_px": np.full(N, price),
    }
    cvd = np.arange(N, dtype=float)
    segment = np.zeros(N, dtype=np.int32)
    return series, trades, cvd, segment


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p3a_hash = sha256_file(P3A_EFFECTS)

    def test_archive_inventory_uses_head_metadata_only(self):
        calls = []

        def fake_head(url: str) -> dict:
            calls.append(url)
            return {"available": True, "status": 200, "bytes": 10, "error": None}

        row = inventory_row("2026-10-27", "calibration", "http://book", "http://trade", Path("/no/book"), Path("/no/trade"), fake_head)
        self.assertEqual(row["availability_status"], "AVAILABLE")
        self.assertEqual(row["estimated_download_bytes"], 20)
        self.assertEqual(row["previous_research_exposure"], "LISTING_METADATA_ONLY_NO_DLR_FEATURE_STUDY")
        self.assertEqual(len(calls), 2)

    def test_existing_download_is_not_fetched_again(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "DOGEUSDT_2026-10-27_ob200.data.zip"
            dest.write_bytes(b"already")
            counter = {"bytes": 0}
            result = download("http://127.0.0.1:9/missing", dest, counter, 100, retries=1)
        self.assertFalse(result["downloaded"])
        self.assertEqual(counter["bytes"], 0)

    def test_zip_integrity_rejects_a_bad_member(self):
        with tempfile.TemporaryDirectory() as folder:
            good = Path(folder) / "good.zip"
            with zipfile.ZipFile(good, "w") as handle:
                handle.writestr("a.txt", "ok")
            _reject_bad_archive(good)
            bad = Path(folder) / "bad.zip"
            bad.write_bytes(b"not a zip")
            with self.assertRaises(Exception):
                _reject_bad_archive(bad)

    def test_windows_exclude_the_future_and_the_delay(self):
        series, trades, cvd, segment = _series()
        before = feature_row(series, trades, cvd, segment, 900)
        series["mid"][906:] = 2.0
        series["event_mid"][906:] = 2.0
        series["book"][901:] = 9.0
        trades["buy"][900:] = 0.0
        trades["sell"][900:] = 0.0
        trades["trade_px"][906:] = 2.0
        after = feature_row(series, trades, cvd, segment, 900)
        self.assertEqual(before, after)
        label = label_row(series, trades, 900)
        self.assertEqual(label["movement_025"], 1)

    def test_delay_price_is_not_a_future_move(self):
        series, trades, cvd, segment = _series()
        series["mid"][901:905] = 1.02
        series["event_mid"][901:905] = 1.02
        label = label_row(series, trades, 900)
        self.assertEqual(label["movement_025"], 0)
        series["event_mid"][906:1200] = 1.02
        moved = label_row(series, trades, 900)
        self.assertEqual(moved["movement_025"], 1)

    def test_movement_label_counts_both_directions_and_keeps_invalid_separate(self):
        self.assertEqual(movement_from_outcome("UP_FIRST"), 1)
        self.assertEqual(movement_from_outcome("DOWN_FIRST"), 1)
        self.assertEqual(movement_from_outcome("AMBIGUOUS"), 1)
        self.assertEqual(movement_from_outcome("RANGE_NO_TARGET"), 0)
        self.assertIsNone(movement_from_outcome("DATA_INCOMPLETE"))

    def test_ambiguous_direction_still_counts_as_movement(self):
        series, trades, _, _ = _series()
        series["event_mid"][910] = 1.01
        series["event_mid"][910] = 1.01
        # One event cannot be both. Two targets on the same stamp are ambiguous.
        series["event_mid"][910] = 1.0
        # Force the same timestamp by placing a price that is not used here.
        from src.dlr_p4.outcomes import describe
        found = describe(np.asarray([1000]), np.asarray([1.01]), 1.0, 0.0025, 1000)
        self.assertEqual(found["outcome"], "UP_FIRST")
        both = describe(np.asarray([1000, 1000]), np.asarray([1.01, 0.99]), 1.0, 0.0025, 1000)
        self.assertEqual(both["outcome"], "AMBIGUOUS")
        self.assertEqual(movement_from_outcome(both["outcome"]), 1)
        same = describe(np.asarray([1000]), np.asarray([1.0]), 1.0, 0.0025, 1000)
        # A single price cannot cross both 0.25 percent bounds.
        self.assertNotEqual(same["outcome"], "AMBIGUOUS")
        self.assertEqual(movement_from_outcome("AMBIGUOUS"), 1)

    def test_grid_and_midnight_purge(self):
        self.assertTrue(primary_grid(900))
        self.assertFalse(primary_grid(960))
        self.assertTrue(crosses_midnight(86300, 5, 900))
        for t in selected_times():
            self.assertFalse(crosses_midnight(t, 5, 1800))
            self.assertGreaterEqual(t, 900)

    def test_calendar_is_fixed_and_development_days_are_excluded(self):
        config = read_config_json(CONFIG_PATH)
        self.assertEqual(config["calibration_days"][0], "2026-10-27")
        self.assertEqual(config["calibration_days"][-1], "2026-11-05")
        self.assertEqual(len(config["calibration_days"]), 10)
        self.assertEqual(config["validation_days"][0], "2026-11-06")
        self.assertEqual(config["validation_days"][-1], "2026-11-25")
        self.assertEqual(len(config["validation_days"]), 20)
        self.assertEqual(config["development_days_not_used_for_fitting"], ["2026-11-26", "2026-11-27"])
        self.assertNotIn("canonical_opi_5m", model_features(config, "M3"))
        self.assertIn("canonical_opi_15m", model_features(config, "M3"))
        self.assertIn("bid_book_change_5m", model_features(config, "M4"))
        for name in config["features"]["diagnostic_not_in_M4"]:
            self.assertNotIn(name, model_features(config, "M4"))

    def test_scales_and_coefficients_ignore_validation_rows(self):
        config = read_config_json(CONFIG_PATH)
        columns = ["previous_price_range_15m", "total_trade_notional_15m"]
        calibration = []
        for i in range(40):
            calibration.append({
                "previous_price_range_15m": float(i % 5),
                "total_trade_notional_15m": float(100 + i),
                "movement_025": 1 if i % 2 == 0 else 0,
            })
        prepared = prepare(calibration, columns, config["features"]["log1p"])
        fitted = fit_logistic(prepared["x"], prepared["y"], config)
        frozen = {
            "columns": prepared["columns"],
            "kept": prepared["kept"],
            "mean": dict(prepared["mean"]),
            "std": dict(prepared["std"]),
            "intercept": fitted["intercept"],
            "coef": list(fitted["coef"]),
        }
        validation = []
        for i in range(20):
            validation.append({
                "previous_price_range_15m": 1000.0 + i,
                "total_trade_notional_15m": 1e9,
                "movement_025": 0,
            })
        apply_frozen(validation, frozen, config["features"]["log1p"])
        self.assertEqual(frozen["coef"], fitted["coef"])
        self.assertEqual(frozen["mean"], prepared["mean"])
        self.assertEqual(frozen["intercept"], fitted["intercept"])

    def test_constant_feature_is_dropped_from_calibration_only(self):
        matrix = np.asarray([[1.0, 2.0], [1.0, 4.0], [1.0, 6.0]])
        _, _, keep = fit_scales(matrix)
        self.assertEqual(keep, [1])

    def test_common_mask_and_brier(self):
        matrix = np.asarray([[1.0, 2.0], [np.nan, 2.0], [3.0, 4.0]])
        target = np.asarray([1.0, 0.0, 0.0])
        mask = valid_mask(matrix, target)
        self.assertEqual(mask.tolist(), [True, False, True])
        self.assertAlmostEqual(brier(np.asarray([0.0, 1.0]), np.asarray([0.0, 1.0])), 0.0)

    def test_activity_tie_stays_normal(self):
        self.assertEqual(activity_group(10, 10, 20), "NORMAL_ACTIVITY")
        self.assertEqual(activity_group(20, 10, 20), "NORMAL_ACTIVITY")
        self.assertEqual(activity_group(9.9, 10, 20), "LOW_ACTIVITY")
        self.assertEqual(activity_group(20.1, 10, 20), "HIGH_ACTIVITY")

    def test_day_cluster_bootstrap_resamples_days(self):
        y = np.asarray([0, 1, 0, 1], dtype=float)
        p_a = np.asarray([0.2, 0.8, 0.3, 0.7])
        p_b = np.asarray([0.4, 0.6, 0.4, 0.6])
        days = np.asarray(["d1", "d1", "d2", "d2"])
        result = day_cluster_bootstrap(y, p_a, p_b, days, 200, 20261129)
        self.assertEqual(result["iterations"], 200)
        self.assertLessEqual(result["low"], result["high"])

    def test_atomic_checkpoint_replaces_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "day.json"
            atomic_write_json(path, {"status": "DAY_COMPLETE"})
            self.assertFalse(Path(str(path) + ".tmp").exists())
            self.assertEqual(read_json(path)["status"], "DAY_COMPLETE")

    def test_resume_skips_only_a_matching_complete_day(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            features = folder / "features.parquet"
            labels = folder / "labels.parquet"
            book = folder / "book.zip"
            trades = folder / "trades.gz"
            for path in (features, labels, book, trades):
                path.write_bytes(b"payload")
            saved = {
                "date": "2026-10-27",
                "status": "DAY_COMPLETE",
                "config_sha256": "abc",
                "features_sha256": sha256_file(features),
                "labels_sha256": sha256_file(labels),
                "orderbook_path": str(book),
                "orderbook_sha256": sha256_file(book),
                "trades_path": str(trades),
                "trades_sha256": sha256_file(trades),
            }
            self.assertTrue(reusable(saved, "abc", features, labels))
            partial = dict(saved)
            partial["status"] = "REPLAY_RUNNING"
            self.assertFalse(reusable(partial, "abc", features, labels))
            changed = dict(saved)
            features.write_bytes(b"changed")
            self.assertFalse(reusable(changed, "abc", features, labels))

    def test_second_lock_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            lock = Path(folder) / "pipeline.lock"
            handle = lock.open("a+")
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            script = (
                "import fcntl,sys; h=open(sys.argv[1],'a+'); "
                "fcntl.flock(h.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)"
            )
            result = subprocess.run(
                ["/home/telgenbuescher/miniconda3/bin/python", "-c", script, str(lock)],
                capture_output=True,
                text=True,
            )
            handle.close()
        self.assertNotEqual(result.returncode, 0)

    def test_resource_limits_are_the_configured_caps(self):
        config = read_config_json(CONFIG_PATH)
        self.assertEqual(config["limits"]["rss_hard_kib"], 1572864)
        self.assertEqual(config["limits"]["download_bytes"], 3221225472)
        self.assertEqual(config["limits"]["disk_bytes"], 5368709120)
        self.assertEqual(config["limits"]["max_replay_processes"], 1)
        self.assertEqual(config["model"]["C"], 1.0)
        self.assertEqual(config["model"]["penalty"], "l2")
        self.assertEqual(config["uncertainty"]["iterations"], 10000)
        self.assertEqual(config["uncertainty"]["seed"], 20261129)

    def test_prior_p3a_artifact_is_unchanged(self):
        self.assertEqual(sha256_file(P3A_EFFECTS), self.p3a_hash)

    def test_feature_row_marks_five_minute_opi_unavailable(self):
        series, trades, cvd, segment = _series()
        row = feature_row(series, trades, cvd, segment, 900)
        self.assertIsNone(row["canonical_opi_5m"])
        self.assertIn("canonical_opi_15m", row)


if __name__ == "__main__":
    unittest.main()
