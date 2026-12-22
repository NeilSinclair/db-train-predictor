"""Loads the pulled extracts into a local DuckDB file.

Column types and the CSV format are given explicitly rather than guessed
from the first rows, so a small or partly empty extract loads the same way
as a full one, and a station name with a comma deep in the file is read
correctly. Times are UTC timestamps; the session time zone is UTC too.

Example::

    $ uv run python -m db_model.load
"""

from pathlib import Path

import duckdb

from db_model import DATA_DIR

DATABASE = DATA_DIR / "model.duckdb"

TYPES = {
    "stations": {"eva": "BIGINT", "timetable_name": "VARCHAR", "name": "VARCHAR",
                 "municipality_code": "VARCHAR"},
    "stops": {
        "stop_id": "VARCHAR", "trip_start": "TIMESTAMPTZ", "eva": "BIGINT",
        "category": "VARCHAR", "train_number": "VARCHAR", "operator": "VARCHAR",
        "planned_arrival": "TIMESTAMPTZ", "planned_departure": "TIMESTAMPTZ",
        "changed_arrival": "TIMESTAMPTZ", "changed_departure": "TIMESTAMPTZ",
        "arrival_cancelled": "INTEGER", "departure_cancelled": "INTEGER",
        "arrival_cancelled_at": "TIMESTAMPTZ", "departure_cancelled_at": "TIMESTAMPTZ",
        "coupled": "INTEGER", "stops_before": "INTEGER", "stops_after": "INTEGER",
        "origin": "VARCHAR", "destination": "VARCHAR",
    },
    "rchg_gaps": {"eva": "BIGINT", "gap_start": "TIMESTAMPTZ", "gap_end": "TIMESTAMPTZ"},
}


def connect(path: Path | str = DATABASE, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Opens a DuckDB database with UTC as the session time zone.

    Args:
        path: The database file, or ``":memory:"``.
        read_only: Open without write access, so other read-only users
            (such as the app's API) can have it open at the same time.

    Returns:
        An open connection.
    """
    conn = duckdb.connect(str(path), read_only=read_only)
    conn.execute("SET TimeZone = 'UTC'")
    return conn


def load(conn: duckdb.DuckDBPyConnection, data_dir: Path = DATA_DIR) -> None:
    """Creates one table per extract, replacing any earlier copy.

    ``stops`` gets ``arrival_delay`` and ``departure_delay`` in minutes:
    the last forecast minus the planned time, NULL without a forecast.

    Args:
        conn: An open connection.
        data_dir: The folder holding ``<table>.csv.gz``.
    """
    for table, types in TYPES.items():
        conn.execute(
            f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM read_csv(?, header = true, "
            "delim = ',', quote = '\"', escape = '\"', columns = ?)",
            [str(data_dir / f"{table}.csv.gz"), types],
        )
    conn.execute("""
        CREATE OR REPLACE TABLE stops AS
        SELECT *,
               date_diff('second', planned_arrival, changed_arrival) / 60.0 AS arrival_delay,
               date_diff('second', planned_departure, changed_departure) / 60.0 AS departure_delay
        FROM stops
    """)


def main() -> None:
    """Loads everything and prints each table's size."""
    conn = connect()
    load(conn)
    for table in TYPES:
        count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"{table}: {count:,} rows")
    conn.close()


if __name__ == "__main__":
    main()
