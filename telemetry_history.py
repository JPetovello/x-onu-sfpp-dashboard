"""Select real chart samples, retaining extrema within time buckets."""

from datetime import datetime, timedelta


MAX_HISTORY_POINTS = 900


def history_rows(db, table, columns, plotted_metrics, cutoff):
    """Return chronological rows from a consistent SQLite snapshot.

    Both callers supply fixed table and column names. Each time bucket can
    contribute up to two rows per plotted metric, plus the range endpoints.
    """
    projection = ", ".join(columns)
    db.execute("BEGIN")
    initial = db.execute(
        f"SELECT rowid, {projection} FROM {table} "  # nosec B608
        "WHERE ts >= ? ORDER BY ts, rowid LIMIT ?",
        (cutoff, MAX_HISTORY_POINTS + 1),
    ).fetchall()
    if len(initial) <= MAX_HISTORY_POINTS:
        return [{column: row[column] for column in columns} for row in initial]

    first = initial[0]
    last = db.execute(
        f"SELECT rowid, ts FROM {table} "  # nosec B608
        "WHERE ts >= ? ORDER BY ts DESC, rowid DESC LIMIT 1",
        (cutoff,),
    ).fetchone()
    selected_ids = {first[0], last[0]}
    start = datetime.fromisoformat(first["ts"])
    # Keep the upper bound exclusive while including samples at the final time.
    end = datetime.fromisoformat(last["ts"]) + timedelta(microseconds=1)
    span = end - start
    bucket_count = (MAX_HISTORY_POINTS - 2) // (2 * len(plotted_metrics))
    bounds = [
        (start + span * index / bucket_count).isoformat()
        for index in range(bucket_count + 1)
    ]

    # Resolve ties toward the early edge for a low and the late edge for a high.
    extrema = ",\n".join(
        f"(SELECT rowid FROM {table} "  # nosec B608
        "WHERE ts >= bucket_start AND ts < bucket_end "
        f"AND {metric} IS NOT NULL "
        f"ORDER BY {metric} {order}, ts {order}, rowid {order} LIMIT 1)"
        for metric in plotted_metrics
        for order in ("ASC", "DESC")
    )
    bucket_values = ", ".join("(?, ?)" for _ in range(bucket_count))
    bucket_parameters = [value for pair in zip(bounds, bounds[1:]) for value in pair]
    for bucket in db.execute(
        f"WITH buckets(bucket_start, bucket_end) AS (VALUES {bucket_values}) "  # nosec B608
        f"SELECT {extrema} FROM buckets",
        bucket_parameters,
    ):
        selected_ids.update(row_id for row_id in bucket if row_id is not None)

    placeholders = ", ".join("?" for _ in selected_ids)
    rows = db.execute(
        f"SELECT {projection} FROM {table} "  # nosec B608
        f"WHERE rowid IN ({placeholders}) ORDER BY ts, rowid",
        tuple(selected_ids),
    )
    return [dict(row) for row in rows]
