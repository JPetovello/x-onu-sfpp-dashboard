import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import app as app_module
from advanced import AdvancedCollector


class HistoryDownsamplingTests(unittest.TestCase):

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()

        self.core_db = os.path.join(
            self.tempdir.name,
            "core.db",
        )

        self.advanced_db = os.path.join(
            self.tempdir.name,
            "advanced.db",
        )

        self.base_time = (
            datetime.now(timezone.utc)
            - timedelta(minutes=30)
        )

        self._create_core_db()
        self._create_advanced_db()

    def tearDown(self):
        self.tempdir.cleanup()

    def _timestamp(self, index):
        return (
            self.base_time
            + timedelta(seconds=index)
        ).isoformat()

    def _create_core_db(self):
        with closing(sqlite3.connect(self.core_db)) as con, con:
            con.execute("""
                CREATE TABLE samples (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    cpu1_tempC REAL,
                    cpu2_tempC REAL,
                    module_voltage REAL,
                    optic_tempC REAL,
                    ploam_state INTEGER,
                    rx_power_dBm REAL,
                    tx_bias_mA REAL,
                    tx_power_dBm REAL
                )
            """)

            con.execute("""
                CREATE INDEX idx_samples_ts
                ON samples(ts)
            """)

    def _create_advanced_db(self):
        with closing(sqlite3.connect(self.advanced_db)) as con, con:
            con.execute("""
                CREATE TABLE advanced_samples (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    gem_id INTEGER,
                    upload_bps REAL,
                    download_bps REAL,
                    key_errors INTEGER,
                    bip_errors INTEGER,
                    corrected_fec_codewords INTEGER,
                    uncorrected_fec_codewords INTEGER,
                    fec_errored_seconds INTEGER,
                    psbd_hec_uncorrected INTEGER,
                    fs_hec_uncorrected INTEGER,
                    ploam_mic_errors INTEGER,
                    active_alarm_count INTEGER,
                    ont_uptime_seconds REAL,
                    load_1m REAL,
                    load_5m REAL,
                    load_15m REAL,
                    memory_total_kb INTEGER,
                    memory_used_kb INTEGER,
                    memory_available_kb INTEGER
                )
            """)

            con.execute("""
                CREATE INDEX idx_advanced_samples_ts
                ON advanced_samples(ts)
            """)

    def _insert_core_rows(self, count):
        rows = [
            (
                self._timestamp(index),
                float(index),
                float(index + 1),
                3.3,
                float(index + 2),
                51,
                -20.0,
                10.0,
                6.0,
            )
            for index in range(count)
        ]

        with closing(sqlite3.connect(self.core_db)) as con, con:
            con.executemany(
                """
                INSERT INTO samples (
                    ts,
                    cpu1_tempC,
                    cpu2_tempC,
                    module_voltage,
                    optic_tempC,
                    ploam_state,
                    rx_power_dBm,
                    tx_bias_mA,
                    tx_power_dBm
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def _insert_advanced_rows(self, count):
        rows = [
            (
                self._timestamp(index),
                index,
            )
            for index in range(count)
        ]

        with closing(sqlite3.connect(self.advanced_db)) as con, con:
            con.executemany(
                """
                INSERT INTO advanced_samples (
                    ts,
                    gem_id
                )
                VALUES (?, ?)
                """,
                rows,
            )

    def _core_history(self):
        with (
            patch.object(
                app_module,
                "DB_PATH",
                self.core_db,
            ),
            patch.object(
                app_module,
                "DATA_DIR",
                self.tempdir.name,
            ),
        ):
            client = app_module.app.test_client()

            response = client.get(
                "/api/history?range=1h"
            )

        self.assertEqual(
            response.status_code,
            200,
        )

        return response.get_json()

    def _advanced_history(self):
        collector = AdvancedCollector.__new__(
            AdvancedCollector
        )

        collector.db_path = self.advanced_db

        return collector.history("1h")

    def test_core_small_history_preserves_every_row(self):
        self._insert_core_rows(10)

        history = self._core_history()

        self.assertEqual(
            len(history),
            10,
        )

        self.assertEqual(
            [row["cpu1_tempC"] for row in history],
            [float(index) for index in range(10)],
        )

    def test_dense_core_history_keeps_endpoints_and_extrema_from_each_series(self):
        self._insert_core_rows(1799)
        with closing(sqlite3.connect(self.core_db)) as con, con:
            con.execute("UPDATE samples SET rx_power_dBm = -35 WHERE ts = ?", (self._timestamp(701),))
            con.execute("UPDATE samples SET tx_power_dBm = 9 WHERE ts = ?", (self._timestamp(703),))
            con.execute("UPDATE samples SET cpu1_tempC = 3000 WHERE ts = ?", (self._timestamp(705),))
            con.execute("UPDATE samples SET cpu2_tempC = -20 WHERE ts = ?", (self._timestamp(707),))
            con.execute("UPDATE samples SET optic_tempC = 3000 WHERE ts = ?", (self._timestamp(709),))

        history = self._core_history()

        self.assertLessEqual(len(history), 900)
        timestamps = [row["ts"] for row in history]
        self.assertEqual(timestamps, sorted(set(timestamps)))
        self.assertEqual(timestamps[0], self._timestamp(0))
        self.assertEqual(timestamps[-1], self._timestamp(1798))
        by_time = {row["ts"]: row for row in history}
        for index, metric, expected in (
            (701, "rx_power_dBm", -35),
            (703, "tx_power_dBm", 9),
            (705, "cpu1_tempC", 3000),
            (707, "cpu2_tempC", -20),
            (709, "optic_tempC", 3000),
        ):
            with self.subTest(metric=metric):
                self.assertEqual(by_time[self._timestamp(index)][metric], expected)

    def test_advanced_small_history_preserves_every_row(self):
        self._insert_advanced_rows(10)

        history = self._advanced_history()

        self.assertEqual(
            len(history),
            10,
        )

        self.assertEqual(
            [row["gem_id"] for row in history],
            list(range(10)),
        )

    def test_dense_advanced_history_keeps_traffic_extrema_and_skips_nulls(self):
        self._insert_advanced_rows(1799)
        with closing(sqlite3.connect(self.advanced_db)) as con, con:
            con.execute("UPDATE advanced_samples SET upload_bps = 800, download_bps = 500")
            con.execute("UPDATE advanced_samples SET upload_bps = NULL WHERE gem_id = 705")
            con.execute("UPDATE advanced_samples SET upload_bps = 2500 WHERE gem_id = 701")
            con.execute("UPDATE advanced_samples SET download_bps = 0 WHERE gem_id = 703")

        history = self._advanced_history()

        self.assertLessEqual(len(history), 900)
        gem_ids = [row["gem_id"] for row in history]
        self.assertEqual(gem_ids, sorted(set(gem_ids)))
        self.assertEqual((gem_ids[0], gem_ids[-1]), (0, 1798))
        by_gem = {row["gem_id"]: row for row in history}
        self.assertEqual(by_gem[701]["upload_bps"], 2500)
        self.assertEqual(by_gem[703]["download_bps"], 0)
        self.assertEqual(min(row["upload_bps"] for row in history if row["upload_bps"] is not None), 800)

    def test_dense_history_with_duplicate_timestamps_keeps_extrema(self):
        self._insert_advanced_rows(901)
        with closing(sqlite3.connect(self.advanced_db)) as con, con:
            con.execute("UPDATE advanced_samples SET ts = ?, upload_bps = 800", (self._timestamp(0),))
            con.execute("UPDATE advanced_samples SET upload_bps = 5000 WHERE gem_id = 550")

        history = self._advanced_history()

        self.assertEqual([row["gem_id"] for row in history], [0, 550, 900])


if __name__ == "__main__":
    unittest.main()
