import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from unittest import mock

import paramiko

from advanced import AdvancedCollector


class SSHAuthenticationTests(unittest.TestCase):
    def setUp(self):
        data_dir = self.enterContext(tempfile.TemporaryDirectory())
        self.db_path = os.path.join(data_dir, "metrics.db")
        self.ssh_client = self.enterContext(mock.patch("advanced.paramiko.SSHClient"))
        self.load_key = self.enterContext(
            mock.patch("advanced.paramiko.RSAKey.from_private_key_file")
        )

    def collector(self, **settings):
        with mock.patch.dict(os.environ, {"SSH_ENABLED": "true", **settings}, clear=True):
            return AdvancedCollector(self.db_path)

    def test_password_only_uses_existing_authentication(self):
        self.collector(SSH_PASSWORD="ont-password")._ssh_client()

        options = self.ssh_client.return_value.connect.call_args.kwargs
        self.assertEqual(options["password"], "ont-password")
        self.assertNotIn("pkey", options)
        self.load_key.assert_not_called()

    def test_rsa_key_authentication_requires_no_ont_password(self):
        path = "/run/secrets/ont_id_rsa"
        self.collector(SSH_KEY_FILE=path, SSH_KEY_PASSPHRASE="key-secret")._ssh_client()

        self.load_key.assert_called_once_with(path, password="key-secret")
        options = self.ssh_client.return_value.connect.call_args.kwargs
        self.assertIs(options["pkey"], self.load_key.return_value)
        self.assertNotIn("password", options)
        self.assertFalse(options["look_for_keys"])
        self.assertFalse(options["allow_agent"])

    def test_rejected_key_does_not_fall_back_to_password(self):
        client = self.ssh_client.return_value
        client.connect.side_effect = paramiko.AuthenticationException("key rejected")
        collector = self.collector(SSH_KEY_FILE="id_rsa", SSH_PASSWORD="ont-password")

        with self.assertRaises(paramiko.AuthenticationException):
            collector._ssh_client()

        client.connect.assert_called_once()
        self.assertNotIn("password", client.connect.call_args.kwargs)
        client.close.assert_called_once_with()
        self.assertFalse(os.path.exists(collector.known_hosts_path))

    def test_missing_key_fails_before_opening_connection(self):
        self.load_key.side_effect = FileNotFoundError("key file missing")
        collector = self.collector(SSH_KEY_FILE="missing", SSH_PASSWORD="ont-password")

        with self.assertRaises(FileNotFoundError):
            collector._ssh_client()

        self.ssh_client.assert_not_called()

    def test_failed_poll_does_not_save_a_sample_and_logs_only_changed_errors(self):
        collector = self.collector(SSH_PASSWORD="ont-password")
        client = self.ssh_client.return_value
        stdout = mock.Mock()
        stderr = mock.Mock()
        stdout.channel.recv_exit_status.return_value = 0
        stderr.read.return_value = b""
        client.exec_command.return_value = (None, stdout, stderr)
        stdout.read.return_value = (
            b"__XONU_STATUS__\nPON PLOAM Status : O5.1, Associated state\n"
            b"__XONU_STATUS_FAILED__\n__XONU_SYSTEM__\nUPTIME 123\n"
        )

        with mock.patch("builtins.print") as log:
            collector.collect_once()
            collector.collect_once()
            log.assert_called_once()
            self.assertIn("ONT PON status command failed", log.call_args.args[0])

            stdout.read.return_value = b"__XONU_STATUS__\n__XONU_SYSTEM__\nUPTIME 123\n"
            collector.collect_once()
            self.assertEqual(log.call_count, 2)

        snapshot = collector.snapshot()
        self.assertFalse(snapshot["online"])
        self.assertIsNone(snapshot["last_success"])
        self.assertIn("missing PON PLOAM Status", snapshot["last_error"])
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM advanced_samples").fetchone()[0], 0)

    def test_failed_alarm_read_preserves_telemetry_without_clearing_alarm(self):
        collector = self.collector(SSH_KEY_FILE="id_rsa")
        pon_status = "__XONU_STATUS__\nPON PLOAM Status : O5.1, Associated state\n"
        active_alarm = "__XONU_ALARMS__\nLoss of signal\n__XONU_ALARMS_OK__\n"
        explicit_clear = "__XONU_ALARMS__\nNo active alarms\n__XONU_ALARMS_OK__\n"
        with (
            mock.patch.object(collector, "_collect_static", return_value={}),
            mock.patch.object(
                collector,
                "_exec",
                side_effect=[
                    pon_status + active_alarm,
                    pon_status + "__XONU_ALARMS__\nNo active alarms\n",
                    pon_status + "__XONU_ALARMS__\n__XONU_ALARMS_OK__\n",
                    pon_status + explicit_clear,
                ],
            ),
            closing(sqlite3.connect(self.db_path)) as db,
        ):
            collector.collect_once()
            for _ in range(2):
                collector.collect_once()
                snapshot = collector.snapshot()
                self.assertTrue(snapshot["online"])
                self.assertIsNone(snapshot["metrics"]["active_alarm_count"])

            samples = db.execute(
                "SELECT pon_state, active_alarm_count FROM advanced_samples ORDER BY rowid"
            ).fetchall()
            self.assertEqual([count for _, count in samples], [1, None, None])
            self.assertTrue(all(state == "O5.1, Associated state" for state, _ in samples))
            cleared = "SELECT COUNT(*) FROM alert_events WHERE alert_type = 'active_alarms_cleared'"
            self.assertEqual(db.execute(cleared).fetchone()[0], 0)

            collector.collect_once()
            self.assertEqual(collector.snapshot()["metrics"]["active_alarm_count"], 0)
            self.assertEqual(db.execute(cleared).fetchone()[0], 1)
