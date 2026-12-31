from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

import numpy as np
import pandas as pd

from fetch import HOUR, collect
import monitor as m


class SourceTests(unittest.TestCase):
    def test_collection_sorts_and_clips_at_utc_boundaries(self):
        chunks = [[[-HOUR, 10], [HOUR, 45]], [[2 * HOUR, 20], [0, 40]]]
        self.assertEqual(collect(chunks, 0, 2 * HOUR), [
            ("1970-01-01T00Z", 40), ("1970-01-01T01Z", 45)
        ])

    def test_duplicate_or_missing_hour_is_fatal(self):
        with self.assertRaisesRegex(ValueError, "Repeated"):
            collect([[(0, 2), (0, 2)]], 0, 2 * HOUR)
        with self.assertRaisesRegex(ValueError, "Expected"):
            collect([[(0, 2)]], 0, 2 * HOUR)

    def test_nan_null_and_sub_hour_records_fail(self):
        for bad in [(0, None), (0, -1), (0, np.nan), (0, np.inf), (12, 100)]:
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "Invalid"):
                collect([[bad]], 0, HOUR)

    def test_bad_snapshot_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "short.csv"
            bad.write_text("utc,mwh\n2023-01-01T00Z,123\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "complete"):
                m.load_series(bad)


class DetectorTests(unittest.TestCase):
    def test_features_use_only_earlier_values(self):
        idx = pd.date_range("2023-01-01", periods=600, freq="h", tz="UTC")
        y = pd.Series(np.arange(len(idx)), index=idx)
        x = m.features(y)
        y.iloc[400:] = 99999
        changed = m.features(y)
        pd.testing.assert_frame_equal(x.iloc[:401], changed.iloc[:401])
        self.assertEqual(99999, changed.lag_1.iloc[401])
        self.assertEqual(1, x.change_168.iloc[400])

    def test_fall_back_preserves_distinct_utc_readings(self):
        hours = pd.date_range("2025-10-26", periods=3, freq="h", tz="UTC")
        x = m.features(pd.Series([9000, 10000, 11000], index=hours))
        self.assertEqual([2, 2, 3], x.hour.tolist())
        self.assertEqual(9000, x.lag_1.iloc[1])

    def test_calibration_uses_absolute_errors_and_higher_quantile(self):
        self.assertEqual(m.calibrate([-4, 3, 0, 1], 0.5), 3)
        for errors, q in [([], 0.5), ([0, np.nan], 0.5), ([0], 1)]:
            with self.assertRaises(ValueError):
                m.calibrate(errors, q)

    def test_episode_edges(self):
        self.assertEqual(m.events([True, True, False, True]), [(0, 2), (3, 4)])
        self.assertEqual(m.events([]), [])
        self.assertEqual(m.events([False, False]), [])

    def test_no_replay_leakage_and_common_shock_denominator(self):
        index = pd.date_range("2024-12-31T22:00Z", periods=5, freq="h")
        frame = pd.DataFrame({
            "actual": [10000] * 5,
            "boosted": [9999, 9000, 5000, 9000, 10000],
            "weekly": [9900, 9000, 9000, 12000, 10000],
            "ramp": [9500, 9000, 10000, 10000, 10000],
        }, index=index)
        replay, info = m.assess(frame, 0.99)
        self.assertEqual(len(replay), 3)
        self.assertEqual(replay.boosted_alert.tolist(), [1, 0, 0])
        self.assertEqual(info["quiet_hours"], 1)
        boosted = info["models"]["boosted"]
        self.assertEqual(boosted["threshold_mwh"], 1000)
        self.assertEqual(boosted["shock_detection"]["1000"], 0)
        self.assertEqual(boosted["shock_detection"]["3000"], 1)

    def test_sql_rebuild_and_peak_sign(self):
        times = pd.date_range("2025-01-31T22:00Z", periods=4, freq="h")
        replay = pd.DataFrame({
            "actual": [10, 10, 10, 10], "boosted": [15, 20, 10, 1], "weekly": 10, "ramp": 10,
            "boosted_alert": [1, 1, 0, 1], "weekly_alert": 0, "ramp_alert": 0,
        }, index=times)
        with closing(sqlite3.connect(":memory:")) as db:
            m.persist(db, replay)
            monthly = m.persist(db, replay)
            self.assertEqual([row["hours"] for row in monthly], [2, 2])
            sql = "SELECT hours, peak_error_mwh FROM episodes ORDER BY episode"
            self.assertEqual(db.execute(sql).fetchall(), [(2, -10), (1, 9)])

    def test_offline_end_to_end(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "results"
            report = m.build_report(path)
            self.assertEqual(report["train_rows"], 8424)
            self.assertEqual(report["calibration_hours"], 8784)
            self.assertEqual(report["replay_hours"], 8760)
            rows = pd.read_csv(path / "hourly.csv")
            episodes = pd.read_csv(path / "episodes.csv")
            boosted = report["quantiles"]["0.99"]["models"]["boosted"]
            self.assertEqual(boosted["episodes"], len(episodes))
            self.assertEqual(boosted["alert_hours"], episodes.hours.sum())
            self.assertEqual(boosted["alert_hours"], rows.boosted_alert.sum())
            self.assertEqual(len(rows), sum(row["hours"] for row in report["monthly"]))
            html = (path.parent / "docs" / "index.html").read_text(encoding="utf-8")
            for marker in ["/*STYLE*/", "/*SCRIPT*/", "/*DATA*/"]:
                self.assertNotIn(marker, html)


if __name__ == "__main__":
    unittest.main()
