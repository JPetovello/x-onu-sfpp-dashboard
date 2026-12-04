import os
import unittest
from unittest.mock import patch

import app as dashboard_app


class DashboardVersionTests(unittest.TestCase):
    def setUp(self):
        auth = patch.multiple(
            dashboard_app,
            DASHBOARD_AUTH_MODE="basic",
            DASHBOARD_AUTH_USERNAME="",
            DASHBOARD_AUTH_PASSWORD="",
        )
        auth.start()
        self.addCleanup(auth.stop)
        self.client = dashboard_app.app.test_client()

    def test_version_on_all_footer_pages(self):
        with patch.dict(os.environ, {
            "DASHBOARD_VERSION": "v0.0.0-test"
        }):
            for path in (
                "/",
                "/advanced",
                "/diagnostics",
                "/alert-history",
                "/alerts-settings",
            ):
                with self.subTest(path=path):
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(
                        "Dashboard · v0.0.0-test · ©".encode(),
                        response.data,
                    )

    def test_development_fallback(self):
        with patch.dict(os.environ):
            os.environ.pop("DASHBOARD_VERSION", None)
            response = self.client.get("/")
            self.assertEqual(response.status_code, 200)
            self.assertIn(
                "Dashboard · development · ©".encode(),
                response.data,
            )
