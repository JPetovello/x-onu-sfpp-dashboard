import os
import tempfile
import unittest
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
