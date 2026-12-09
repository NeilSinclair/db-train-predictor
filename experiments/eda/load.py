"""Loads the extracted tables into a local DuckDB file for analysis.

The CSV files come from ``extract.py`` (see its docstring). Times are
stored as UTC timestamps; ``local_*`` columns give German local time for
time-of-day features.

Example::

    $ uv run --group eda python experiments/eda/load.py
"""

from pathlib import Path

import duckdb

DATA = Path(__file__).resolve().parents[2] / "data" / "eda"
DATABASE = DATA / "eda.duckdb"
TABLES = ["stations", "plan_fetches", "messages", "stops", "history"]


def connect(path: Path = DATABASE) -> duckdb.DuckDBPyConnection:
    """Opens the analysis database, with UTC as the session time zone.

    Args:
        path: The DuckDB file.

    Returns:
        An open connection.
    """
    conn = duckdb.connect(str(path))
    conn.execute("SET TimeZone = 'UTC'")
    return conn


def load(conn: duckdb.DuckDBPyConnection) -> None:
    """Creates one table per extracted CSV file, replacing any earlier copy.

    Args:
        conn: An open connection.
    """
    for table in TABLES:
        conn.execute(
            f"CREATE OR REPLACE TABLE {table} AS "
            f"SELECT * FROM read_csv('{DATA / table}.csv.gz', header = true, sample_size = -1)"
        )
    # Delay in minutes and German local time, used throughout the analysis.
    conn.execute("""
        CREATE OR REPLACE TABLE stops AS
        SELECT *,
               date_diff('second', planned_arrival, changed_arrival) / 60.0 AS arrival_delay,
               date_diff('second', planned_departure, changed_departure) / 60.0 AS departure_delay,
               timezone('Europe/Berlin', COALESCE(planned_departure, planned_arrival)) AS local_time
        FROM stops
    """)


def main() -> None:
    """Loads everything and prints each table's size and column types."""
    conn = connect()
    load(conn)
    for table in TABLES:
        count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        types = conn.execute(f"DESCRIBE {table}").fetchall()
        print(f"{table}: {count:,} rows")
        print("   ", ", ".join(f"{name} {kind}" for name, kind, *_ in types))
    conn.close()


if __name__ == "__main__":
    main()
