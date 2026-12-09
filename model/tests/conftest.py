"""Shared helpers: hand-made extracts in the format ``extract.py`` writes."""

import csv
import gzip
import itertools
from datetime import datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from db_model.load import TYPES, connect, load

EVA = 8000105
STATIONS = [
    {"eva": EVA, "timetable_name": "Frankfurt(Main)Hbf", "name": "Frankfurt (Main) Hauptbahnhof",
     "municipality_code": "06412000"},
    {"eva": 8011160, "timetable_name": "Berlin Hbf", "name": "Berlin Hauptbahnhof",
     "municipality_code": "11000000"},
]
_ids = itertools.count(1)


def iso(day: str, time: str, minutes: float = 0) -> str:
    """Formats a UTC time the way the collector stores it.

    Args:
        day: The date, ``YYYY-MM-DD``.
        time: The UTC time, ``HH:MM``.
        minutes: Minutes to add.

    Returns:
        An ISO 8601 string with a ``+00:00`` offset.
    """
    moment = datetime.fromisoformat(f"{day}T{time}:00+00:00") + timedelta(minutes=minutes)
    return moment.isoformat()


def stop(day: str = "2026-11-20", time: str = "09:00", arrival_delay: float | None = 0,
         departure_delay: float | None = 0, **overrides) -> dict:
    """Builds one ``stops`` extract row: an ICE that arrives at ``time`` UTC.

    Args:
        day: The planned date (UTC).
        time: The planned arrival (UTC); departure is 5 minutes later.
        arrival_delay: Minutes of the last arrival forecast, or None for
            no forecast.
        departure_delay: Likewise for the departure.
        **overrides: Any other column.

    Returns:
        The row, keyed by the extract's column names.
    """
    n = next(_ids)
    row = {
        "stop_id": f"{n}-2611200800-4",
        "trip_start": iso(day, time, -120),
        "eva": EVA,
        "category": "ICE",
        "train_number": "100",
        "operator": "80",
        "planned_arrival": iso(day, time),
        "planned_departure": iso(day, time, 5),
        "changed_arrival": None if arrival_delay is None else iso(day, time, arrival_delay),
        "changed_departure": None if departure_delay is None else iso(day, time, 5 + departure_delay),
        "arrival_cancelled": 0,
        "departure_cancelled": 0,
        "arrival_cancelled_at": None,
        "departure_cancelled_at": None,
        "coupled": 0,
        "stops_before": 3,
        "stops_after": 2,
        "origin": "München Hbf",
        "destination": "Berlin Hbf",
    }
    row.update(overrides)
    return row


def write_csv_gz(path: Path, columns: list[str], rows: list[dict]) -> None:
    """Writes rows as gzip CSV, with None as an empty field like the extract.

    Args:
        path: The file to write.
        columns: The header, in order.
        rows: The rows, keyed by column.
    """
    with gzip.open(path, "wt", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(columns)
        for row in rows:
            writer.writerow([row.get(c) for c in columns])


@pytest.fixture
def make_db(tmp_path: Path):
    """Returns a function that writes extracts and loads them into DuckDB.

    The function takes ``stops`` and optional ``gaps`` (rows of
    ``rchg_gaps``) and returns an in-memory connection.
    """
    def make(stops: list[dict], gaps: list[dict] | None = None) -> duckdb.DuckDBPyConnection:
        """Writes the extracts and loads them.

        Args:
            stops: Rows of the stops extract, e.g. from ``stop``.
            gaps: Rows of the rchg_gaps extract.

        Returns:
            An in-memory connection with the loaded tables.
        """
        write_csv_gz(tmp_path / "stations.csv.gz", list(TYPES["stations"]), STATIONS)
        write_csv_gz(tmp_path / "stops.csv.gz", list(TYPES["stops"]), stops)
        write_csv_gz(tmp_path / "rchg_gaps.csv.gz", list(TYPES["rchg_gaps"]), gaps or [])
        conn = connect(":memory:")
        load(conn, tmp_path)
        return conn

    return make
