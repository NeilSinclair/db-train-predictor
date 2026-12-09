"""Tests for the extract script that runs on the VPS."""

import csv
import gzip
import io
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from db_ml.db import MIGRATIONS, init_db

from db_model import extract
from db_model.load import TYPES


@pytest.fixture
def database(tmp_path: Path) -> Path:
    """A collector database with the real schema, one station and two stops."""
    path = tmp_path / "db_ml.sqlite"
    conn = sqlite3.connect(path)
    init_db(conn)
    conn.execute("INSERT INTO stations VALUES (1866, 'Frankfurt (Main) Hauptbahnhof', 'Frankfurt am Main', "
                 "'06412000', 773068, 50.107, 8.663)")
    conn.execute("INSERT INTO station_evas VALUES (8000105, 1866, 'Frankfurt(Main)Hbf', 1)")
    columns = ("stop_id, trip_id, trip_start, stop_index, eva, category, train_number, operator, "
               "planned_arrival, planned_departure, changed_arrival, arrival_cancelled, "
               "route_before, route_after, coupled_with, first_seen_at, last_updated_at")
    conn.execute(f"INSERT INTO stops ({columns}) VALUES "
                 "('a-2611200800-4', 'a', '2026-11-20T07:00:00+00:00', 4, 8000105, 'ICE', '100', '80', "
                 "'2026-11-20T09:00:00+00:00', '2026-11-20T09:05:00+00:00', '2026-11-20T09:07:00+00:00', 0, "
                 "'München Hbf|Nürnberg Hbf', 'Kassel-Wilhelmshöhe|Berlin Hbf', 'b-2611200800-4', "
                 "'2026-11-19T20:00:00+00:00', '2026-11-20T09:07:00+00:00')")
    conn.execute(f"INSERT INTO stops ({columns}) VALUES "
                 "('c-2611200900-1', 'c', '2026-11-20T09:00:00+00:00', 1, 8000105, 'RE', '4500', NULL, "
                 "NULL, '2026-11-20T09:00:00+00:00', NULL, 0, NULL, 'Mainz Hbf', NULL, "
                 "'2026-11-19T20:00:00+00:00', '2026-11-19T20:00:00+00:00')")
    conn.execute("INSERT INTO rchg_gaps VALUES (8000105, '2026-11-20T10:00:00+00:00', '2026-11-20T10:05:00+00:00')")
    conn.commit()
    conn.close()
    return path


def read(conn: sqlite3.Connection, table: str) -> list[dict]:
    """Runs the extract for one table and parses its CSV.

    Args:
        conn: A connection to the collector database.
        table: The table to extract.

    Returns:
        The rows, keyed by the header.
    """
    out = io.StringIO()
    extract.extract(conn, table, out)
    out.seek(0)
    return list(csv.DictReader(out))


def test_route_summary_counts_stops_and_finds_the_ends():
    assert extract.route_summary("A|B", "C|D|E") == (2, 3, "A", "E")


def test_route_summary_at_the_first_and_last_station():
    assert extract.route_summary(None, "B|C") == (0, 2, "", "C")
    assert extract.route_summary("A|B", "") == (2, 0, "A", "")


def test_every_table_has_the_columns_load_expects(database):
    conn = sqlite3.connect(database)
    for table in extract.QUERIES:
        out = io.StringIO()
        extract.extract(conn, table, out)
        header = out.getvalue().splitlines()[0].split(",")
        assert header == list(TYPES[table])


def test_stops_are_reduced_to_what_training_needs(database):
    rows = read(sqlite3.connect(database), "stops")
    by_id = {r["stop_id"]: r for r in rows}
    ice = by_id["a-2611200800-4"]
    assert (ice["stops_before"], ice["stops_after"], ice["origin"], ice["destination"]) == (
        "2", "2", "München Hbf", "Berlin Hbf")
    assert ice["coupled"] == "1"
    assert ice["changed_arrival"] == "2026-11-20T09:07:00+00:00"
    first = by_id["c-2611200900-1"]
    assert (first["stops_before"], first["origin"], first["coupled"]) == ("0", "", "0")
    assert first["planned_arrival"] == ""


def test_stations_and_gaps_are_extracted(database):
    conn = sqlite3.connect(database)
    assert read(conn, "stations") == [{"eva": "8000105", "timetable_name": "Frankfurt(Main)Hbf",
                                      "name": "Frankfurt (Main) Hauptbahnhof",
                                      "municipality_code": "06412000"}]
    assert read(conn, "rchg_gaps") == [{"eva": "8000105", "gap_start": "2026-11-20T10:00:00+00:00",
                                       "gap_end": "2026-11-20T10:05:00+00:00"}]


def test_the_script_runs_with_the_standard_library_only(database):
    # -S skips site-packages, as in the collector image, where only the
    # standard library is guaranteed; -I ignores the environment too.
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-", str(database), "stops"],
        stdin=Path(extract.__file__).open("rb"), capture_output=True, check=True,
    )
    lines = gzip.decompress(result.stdout).decode().splitlines()
    assert lines[0].split(",") == list(TYPES["stops"])
    assert len(lines) == 3


def test_a_database_from_before_migration_4_has_no_gaps(tmp_path):
    conn = sqlite3.connect(tmp_path / "old.sqlite")
    init_db(conn, MIGRATIONS[:3])
    out = io.StringIO()
    assert extract.extract(conn, "rchg_gaps", out) == 0
    assert out.getvalue().splitlines() == ["eva,gap_start,gap_end"]
