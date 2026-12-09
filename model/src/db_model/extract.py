"""Extracts the columns training needs from a copy of the collector's database.

Runs on the VPS inside the collector image, which has only the standard
library, against the nightly backup copy, never the live database (D28).
``pull`` pipes this file to the VPS over SSH and saves the output; it
writes one table as gzip-compressed CSV to stdout::

    $ python extract.py /b/db_ml.sqlite stops > stops.csv.gz

Route strings are reduced to stop counts and the trip's first and last
station, which keeps the download small. This module must not import
anything outside the standard library.
"""

import csv
import gzip
import sqlite3
import sys
from typing import IO

QUERIES = {
    "stations": """
        SELECT e.eva, e.timetable_name, s.name, s.municipality_code
        FROM station_evas e JOIN stations s USING (station_number)
    """,
    "stops": """
        SELECT stop_id, trip_start, eva, category, train_number, operator,
               planned_arrival, planned_departure, changed_arrival, changed_departure,
               arrival_cancelled, departure_cancelled, arrival_cancelled_at,
               departure_cancelled_at, route_before, route_after,
               (coupled_with IS NOT NULL) AS coupled
        FROM stops
    """,
    "rchg_gaps": "SELECT eva, gap_start, gap_end FROM rchg_gaps",
}

# Tables added by a later migration, with their columns. A database from
# before that migration gets an empty table: rchg_gaps (migration 4, D26)
# has no gaps to report before it existed.
LATER_TABLES = {"rchg_gaps": ["eva", "gap_start", "gap_end"]}

# The columns that replace route_before and route_after in the stops table.
ROUTE_COLUMNS = ["stops_before", "stops_after", "origin", "destination"]


def route_summary(route_before: str | None, route_after: str | None) -> tuple[int, int, str, str]:
    """Reduces a stop's route strings to counts and end points.

    Args:
        route_before: The planned stations before this one, ``|``-separated.
        route_after: The planned stations after this one, ``|``-separated.

    Returns:
        Stops before, stops after, the trip's first station and its last
        station. An end point is an empty string when this station is that
        end.
    """
    before = route_before.split("|") if route_before else []
    after = route_after.split("|") if route_after else []
    return len(before), len(after), before[0] if before else "", after[-1] if after else ""


def extract(conn: sqlite3.Connection, table: str, out: IO[str]) -> int:
    """Writes one table as CSV, with a header row.

    Args:
        conn: A connection to the collector's database.
        table: One of the keys of ``QUERIES``.
        out: A text stream to write the CSV to.

    Returns:
        The number of rows written, not counting the header.
    """
    writer = csv.writer(out)
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    if table in LATER_TABLES and not exists:
        writer.writerow(LATER_TABLES[table])
        return 0
    cursor = conn.execute(QUERIES[table])
    columns = [d[0] for d in cursor.description]
    rows = 0
    if table == "stops":
        i_before, i_after = columns.index("route_before"), columns.index("route_after")
        keep = [i for i in range(len(columns)) if i not in (i_before, i_after)]
        writer.writerow([columns[i] for i in keep] + ROUTE_COLUMNS)
        for row in cursor:
            writer.writerow([row[i] for i in keep] + list(route_summary(row[i_before], row[i_after])))
            rows += 1
    else:
        writer.writerow(columns)
        for row in cursor:
            writer.writerow(row)
            rows += 1
    return rows


def main() -> None:
    """Writes the table named on the command line to stdout as CSV.gz.

    Usage: ``extract.py DATABASE TABLE``. The database is opened read-only
    and as immutable, so reading it takes no locks.
    """
    path, table = sys.argv[1], sys.argv[2]
    conn = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
    with gzip.open(sys.stdout.buffer, "wt", newline="", compresslevel=6) as out:
        extract(conn, table, out)
    conn.close()


if __name__ == "__main__":
    main()
