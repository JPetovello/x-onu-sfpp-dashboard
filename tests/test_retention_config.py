import json
import os
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest.mock import call, patch

from retention import CLEANUP_INTERVAL_SECONDS, CLEANUP_RETRY_SECONDS, RetentionManager


class RetentionConfigTests(unittest.TestCase):

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(
            self.tempdir.name,
            "retention.db",
        )
        self.manager = RetentionManager(
            self.db_path,
            new_install=True,
        )

    def tearDown(self):
        self.tempdir.cleanup()

    def _store_raw(self, value):
        with closing(self.manager._connect_db()) as con, con:
            con.execute(
                """
                UPDATE retention_config
                SET config_json = ?
                WHERE id = 1
                """,
                (value,),
            )

    def test_malformed_json_falls_back_to_defaults(self):
        self._store_raw("{not-json")

        self.assertEqual(
            self.manager.get_config(),
            {
                "telemetry_days": 90,
                "alert_days": 365,
            },
        )

    def test_non_object_json_falls_back_to_defaults(self):
        self._store_raw("[]")

        self.assertEqual(
            self.manager.get_config(),
            {
                "telemetry_days": 90,
                "alert_days": 365,
            },
        )

    def test_invalid_fields_fall_back_independently(self):
        self._store_raw(
            json.dumps(
                {
                    "telemetry_days": "bad",
                    "alert_days": 90,
                }
            )
        )

        self.assertEqual(
            self.manager.get_config(),
            {
                "telemetry_days": 90,
                "alert_days": 90,
            },
        )

        self._store_raw(
            json.dumps(
                {
                    "telemetry_days": 30,
                    "alert_days": "bad",
                }
            )
        )

        self.assertEqual(
            self.manager.get_config(),
            {
                "telemetry_days": 30,
                "alert_days": 365,
            },
        )

    def test_legacy_positive_telemetry_value_is_preserved(self):
        self._store_raw(
            json.dumps(
                {
                    "telemetry_days": 45,
                    "alert_days": 90,
                }
            )
        )

        self.assertEqual(
            self.manager.get_config(),
            {
                "telemetry_days": 45,
                "alert_days": 90,
            },
        )

    def test_pathological_telemetry_value_falls_back_to_default(self):
        self._store_raw(
            json.dumps(
                {
                    "telemetry_days": 10**12,
                    "alert_days": 90,
                }
            )
        )

        self.assertEqual(
            self.manager.get_config(),
            {
                "telemetry_days": 90,
                "alert_days": 90,
            },
        )

    def test_boolean_values_are_rejected(self):
        self._store_raw(
            json.dumps(
                {
                    "telemetry_days": True,
                    "alert_days": False,
                }
            )
        )

        self.assertEqual(
            self.manager.get_config(),
            {
                "telemetry_days": 90,
                "alert_days": 365,
            },
        )

    def test_worker_runs_immediately_and_retries_a_failed_cleanup(self):
        with (
            patch.object(
                self.manager._cleanup_requested,
                "wait",
                side_effect=[False, False, True, StopIteration],
            ) as wait,
            patch.object(
                self.manager,
                "cleanup",
                side_effect=[None, RuntimeError("database busy"), None],
            ) as cleanup,
            patch("builtins.print") as log,
        ):
            with self.assertRaises(StopIteration):
                self.manager.cleanup_loop()

        self.assertEqual(
            wait.call_args_list,
            [call(0), call(CLEANUP_INTERVAL_SECONDS), call(CLEANUP_RETRY_SECONDS),
             call(CLEANUP_INTERVAL_SECONDS)],
        )
        self.assertEqual(cleanup.call_count, 3)
        log.assert_called_once_with("Retention cleanup failed: RuntimeError: database busy")

    def test_saved_policy_wakes_cleanup_and_respects_unlimited_history(self):
        self.manager.save_config({"telemetry_days": 90})
        self.assertFalse(self.manager._cleanup_requested.is_set())
        now = datetime.now(timezone.utc)
        timestamps = [(now.isoformat(),), ((now - timedelta(days=60)).isoformat(),)]
        tables = ("samples", "advanced_samples", "alert_events")
        with closing(self.manager._connect_db()) as con, con:
            for table in tables:
                con.execute(f"CREATE TABLE {table} (ts TEXT NOT NULL)")
                con.executemany(f"INSERT INTO {table} VALUES (?)", timestamps)

        self.manager.save_config({"telemetry_days": 30, "alert_days": None})
        self.assertTrue(self.manager._cleanup_requested.is_set())
        self.assertEqual(self.manager.get_config(), {"telemetry_days": 30, "alert_days": None})
        self.assertEqual(
            self.manager.cleanup(),
            {"samples": 1, "advanced_samples": 1, "alert_events": 0},
        )
        with closing(self.manager._connect_db()) as con:
            self.assertEqual(con.execute("SELECT ts FROM samples").fetchone()[0], timestamps[0][0])
            self.assertEqual(con.execute("SELECT COUNT(*) FROM alert_events").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
