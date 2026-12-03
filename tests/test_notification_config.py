import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from notifications import NotificationManager


class NotificationTokenConfigTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.db_path = Path(directory) / "metrics.db"
        with patch("notifications.threading.Thread.start"):
            self.manager = NotificationManager(self.db_path)

        config = self.manager.get_config()
        config["gotify"].update(
            enabled=True, server_url="https://gotify.example", token="gotify-fixture"
        )
        config["ntfy"].update(
            enabled=True, server_url="https://ntfy.example", topic="alerts", token="ntfy-fixture"
        )
        self.manager.save_config(config)

    def saved_settings(self, provider):
        with closing(sqlite3.connect(self.db_path)) as db:
            row = db.execute("SELECT config_json FROM notification_config WHERE id = 1").fetchone()
        return json.loads(row[0])[provider]

    def test_server_change_requires_explicit_token_decision(self):
        for provider in ("gotify", "ntfy"):
            with self.subTest(provider=provider):
                before = self.saved_settings(provider)
                config = self.manager.get_config()
                config[provider]["server_url"] = f"https://{provider}.example/new"

                with self.assertRaisesRegex(ValueError, "Enter a token for the new server"):
                    self.manager.save_config(config)

                self.assertEqual(self.saved_settings(provider), before)
                self.assertEqual(self.manager.get_config()[provider]["server_url"], before["server_url"])

    def test_edits_on_same_server_keep_saved_token(self):
        config = self.manager.get_config()
        config["gotify"]["enabled"] = False
        config["ntfy"]["topic"] = "new-topic"
        config["ntfy"]["server_url"] = " https://ntfy.example/ "

        saved = self.manager.save_config(config)

        for provider in ("gotify", "ntfy"):
            with self.subTest(provider=provider):
                self.assertTrue(saved[provider]["token_configured"])
                self.assertEqual(saved[provider]["token"], "")
                self.assertEqual(self.saved_settings(provider)["token"], f"{provider}-fixture")

    def test_server_change_accepts_explicit_replacement(self):
        config = self.manager.get_config()
        for provider in ("gotify", "ntfy"):
            config[provider].update(
                server_url=f"https://replacement-{provider}.example", token="replacement-fixture"
            )

        saved = self.manager.save_config(config)

        for provider in ("gotify", "ntfy"):
            with self.subTest(provider=provider):
                self.assertTrue(saved[provider]["token_configured"])
                self.assertEqual(saved[provider]["token"], "")
                self.assertEqual(self.saved_settings(provider)["token"], "replacement-fixture")

    def test_server_change_can_explicitly_clear_saved_token(self):
        config = self.manager.get_config()
        config["gotify"].update(
            enabled=False, server_url="https://other-gotify.example", token_configured=False
        )
        config["ntfy"].update(server_url="https://other-ntfy.example", token_configured=False)

        saved = self.manager.save_config(config)

        self.assertFalse(saved["gotify"]["enabled"])
        self.assertTrue(saved["ntfy"]["enabled"])
        for provider in ("gotify", "ntfy"):
            with self.subTest(provider=provider):
                self.assertFalse(saved[provider]["token_configured"])
                self.assertEqual(self.saved_settings(provider)["token"], "")
