import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from threading import Event


TELEMETRY_RETENTION_OPTIONS = {
    7,
    30,
    60,
    90,
    180,
    365,
}

ALERT_RETENTION_OPTIONS = {
    30,
    90,
    180,
    365,
}

CLEANUP_INTERVAL_SECONDS = 3600
CLEANUP_RETRY_SECONDS = 60


class RetentionManager:
    """Manage telemetry and alert-history retention settings and cleanup.

    New installations use the dashboard's current retention defaults. Existing
    installations without saved dashboard-managed retention configuration keep
    their legacy telemetry retention value so an upgrade does not silently
    change established data-retention behavior.
    """

    def __init__(
        self,
        db_path,
        legacy_telemetry_days=30,
        new_install=False,
    ):
        self.db_path = db_path
        self.legacy_telemetry_days = max(
            1,
            int(legacy_telemetry_days),
        )
        self.new_install = bool(new_install)
        self._cleanup_requested = Event()

        self._init_db()

    def _connect_db(self):
        con = sqlite3.connect(
            self.db_path,
            timeout=30,
        )
        con.row_factory = sqlite3.Row
        return con

    def _default_config(self):
        """Return defaults appropriate for a new or migrated installation.

        Existing installations inherit their legacy telemetry retention value;
        new installations begin with the current dashboard default.
        """

        if self.new_install:
            telemetry_days = 90
        else:
            telemetry_days = (
                self.legacy_telemetry_days
            )

        return {
            "telemetry_days": telemetry_days,
            "alert_days": 365,
        }

    def _init_db(self):
        with closing(self._connect_db()) as con, con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS retention_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    config_json TEXT NOT NULL
                )
                """
            )

            row = con.execute(
                """
                SELECT config_json
                FROM retention_config
                WHERE id = 1
                """
            ).fetchone()

            if row is None:
                con.execute(
                    """
                    INSERT INTO retention_config (
                        id,
                        config_json
                    )
                    VALUES (1, ?)
                    """,
                    (
                        json.dumps(
                            self._default_config()
                        ),
                    ),
                )

    def get_config(self):
        with closing(self._connect_db()) as con:
            return self._read_config(con)

    def _read_config(self, con):
        row = con.execute(
            "SELECT config_json FROM retention_config WHERE id = 1"
        ).fetchone()

        if row is None:
            return self._default_config()

        try:
            config = json.loads(
                row["config_json"]
            )
        except (
            TypeError,
            ValueError,
            json.JSONDecodeError,
        ):
            return self._default_config()

        defaults = self._default_config()

        if not isinstance(config, dict):
            return defaults

        telemetry_days = config.get(
            "telemetry_days",
            defaults["telemetry_days"],
        )

        telemetry_days_valid = (
            telemetry_days is None
            or (
                isinstance(telemetry_days, int)
                and not isinstance(telemetry_days, bool)
                and telemetry_days > 0
            )
        )

        if (
            telemetry_days_valid
            and telemetry_days is not None
        ):
            try:
                datetime.now(timezone.utc) - timedelta(
                    days=telemetry_days
                )
            except (OverflowError, ValueError):
                telemetry_days_valid = False

        if not telemetry_days_valid:
            telemetry_days = defaults[
                "telemetry_days"
            ]

        alert_days = config.get(
            "alert_days",
            defaults["alert_days"],
        )

        if (
            alert_days is not None
            and (
                isinstance(alert_days, bool)
                or not isinstance(alert_days, int)
                or alert_days not in ALERT_RETENTION_OPTIONS
            )
        ):
            alert_days = defaults[
                "alert_days"
            ]

        return {
            "telemetry_days": telemetry_days,
            "alert_days": alert_days,
        }

    @staticmethod
    def _validate_days(
        value,
        allowed,
        field_name,
    ):
        if value is None:
            return None

        if isinstance(value, bool):
            raise ValueError(
                f"{field_name} must be a supported "
                "retention period or null"
            )

        try:
            value = int(value)
        except (TypeError, ValueError):
            raise ValueError(
                f"{field_name} must be a supported "
                "retention period or null"
            )

        if value not in allowed:
            raise ValueError(
                f"Unsupported {field_name}: {value}"
            )

        return value

    def save_config(self, config):
        """Validate and persist retention configuration.

        An unchanged legacy telemetry retention value is preserved even when it
        is not one of the current selectable UI options. This allows upgraded
        installations to retain their previous effective policy until the user
        deliberately chooses a new value.
        """

        if not isinstance(config, dict):
            raise ValueError(
                "Retention configuration must be "
                "a JSON object"
            )

        with closing(self._connect_db()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            current = self._read_config(con)
            current_telemetry_days = current["telemetry_days"]
            telemetry_value = config.get("telemetry_days", current_telemetry_days)

            # A legacy period can remain in effect until the user changes it.
            if (
                type(current_telemetry_days) is int
                and telemetry_value == current_telemetry_days
            ):
                telemetry_days = current_telemetry_days
            else:
                telemetry_days = self._validate_days(
                    telemetry_value, TELEMETRY_RETENTION_OPTIONS, "telemetry_days"
                )

            alert_days = self._validate_days(
                config.get("alert_days", current["alert_days"]),
                ALERT_RETENTION_OPTIONS,
                "alert_days",
            )

            saved = {"telemetry_days": telemetry_days, "alert_days": alert_days}
            con.execute(
                """
                INSERT INTO retention_config (
                    id,
                    config_json
                )
                VALUES (1, ?)
                ON CONFLICT(id) DO UPDATE SET
                    config_json = excluded.config_json
                """,
                (
                    json.dumps(saved),
                ),
            )

        if saved != current:
            self._cleanup_requested.set()

        return saved

    def cleanup_loop(self):
        """Run cleanup at startup, after policy changes, and on a timer."""
        delay = 0
        while True:
            self._cleanup_requested.wait(delay)
            self._cleanup_requested.clear()
            try:
                self.cleanup()
            except Exception as exc:
                print(f"Retention cleanup failed: {type(exc).__name__}: {exc}")
                delay = CLEANUP_RETRY_SECONDS
            else:
                delay = CLEANUP_INTERVAL_SECONDS

    def cleanup(self):
        """Delete telemetry and alert events older than configured cutoffs."""

        deleted = {
            "samples": 0,
            "advanced_samples": 0,
            "alert_events": 0,
        }

        with closing(self._connect_db()) as con, con:
            # Keep the policy read and the deletes in one write transaction.
            con.execute("BEGIN IMMEDIATE")
            config = self._read_config(con)
            now = datetime.now(timezone.utc)
            telemetry_days = config["telemetry_days"]
            alert_days = config["alert_days"]

            if telemetry_days is not None:
                cutoff = (
                    now
                    - timedelta(
                        days=telemetry_days
                    )
                ).isoformat()

                samples_cursor = con.execute(
                    """
                    DELETE FROM samples
                    WHERE ts < ?
                    """,
                    (cutoff,),
                )

                deleted["samples"] = (
                    samples_cursor.rowcount
                )

                advanced_cursor = con.execute(
                    """
                    DELETE FROM advanced_samples
                    WHERE ts < ?
                    """,
                    (cutoff,),
                )

                deleted["advanced_samples"] = (
                    advanced_cursor.rowcount
                )

            if alert_days is not None:
                cutoff = (
                    now
                    - timedelta(
                        days=alert_days
                    )
                ).isoformat()

                cursor = con.execute(
                    """
                    DELETE FROM alert_events
                    WHERE ts < ?
                    """,
                    (cutoff,),
                )

                deleted["alert_events"] = (
                    cursor.rowcount
                )

        return deleted
