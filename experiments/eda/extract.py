"""Extracts a compact copy of the collected data for exploratory analysis.

Runs on the VPS inside the collector image, which has only the standard
library, against the nightly backup copy (D19, D24), never the live
database. Writes one table as gzip-compressed CSV to stdout, so the output
can be streamed over SSH::

    $ ssh neil@46.62.159.140 'docker run --rm -i --user 10001:10001 \\
        -v /var/lib/db-ml-backup:/b:ro --entrypoint python db-ml \\
        - /b/db_ml.sqlite stops' < experiments/eda/extract.py \\
        > data/eda/stops.csv.gz

Route strings are reduced to what the analysis needs (stop counts, the
trip's first and last station), which keeps the download small.
"""

import csv
import gzip
import sqlite3
import sys

# The week whose full update history is extracted, to check how stable the
# final forecasts are (D26).
HISTORY_FROM = "2026-12-01"
HISTORY_TO = "2026-12-08"

QUERIES = {
    "stations": """
        SELECT e.eva, e.timetable_name, e.collect, s.station_number, s.name, s.city,
               s.municipality_code, s.population, s.latitude, s.longitude
        FROM station_evas e JOIN stations s USING (station_number)
    """,
    "stops": """
        SELECT stop_id, trip_id, trip_start, stop_index, eva, category, train_number,
               operator, line, planned_arrival, planned_departure, changed_arrival,
               changed_departure, planned_platform, changed_platform,
               arrival_cancelled, departure_cancelled, arrival_cancelled_at,
               departure_cancelled_at, route_before, route_after,
               coupled_with IS NOT NULL AS coupled,
               COALESCE(changed_route_before, '') != '' OR COALESCE(changed_route_after, '') != ''
                   AS diverted,
               first_seen_at, last_updated_at
        FROM stops
    """,
    "messages": """
        SELECT stop_id, message_id, type, code, category, message_time, valid_from,
               valid_to, priority
        FROM stop_messages
    """,
    "history": f"""
        SELECT c.stop_id, c.observed_at, c.source, c.changed_arrival, c.changed_departure,
               c.arrival_cancelled, c.departure_cancelled
        FROM stop_changes c JOIN stops s USING (stop_id)
        WHERE s.planned_arrival >= '{HISTORY_FROM}' AND s.planned_arrival < '{HISTORY_TO}'
    """,
    "plan_fetches": "SELECT eva, hour_label, fetched_at FROM plan_fetches",
}


def route_summary(route_before: str | None, route_after: str | None) -> tuple[int, int, str, str]:
    """Reduces a stop's route strings to counts and end points.

    Args:
        route_before: The planned stations before this one, ``|``-separated.
        route_after: The planned stations after this one, ``|``-separated.

    Returns:
        Stops before, stops after, the trip's first station and its last
        station. A missing end point means this station is that end, and is
        returned as an empty string.
    """
    before = route_before.split("|") if route_before else []
    after = route_after.split("|") if route_after else []
    return len(before), len(after), before[0] if before else "", after[-1] if after else ""


def main() -> None:
    """Writes the table named on the command line to stdout as CSV.gz."""
    path, table = sys.argv[1], sys.argv[2]
    conn = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
    cursor = conn.execute(QUERIES[table])
    columns = [d[0] for d in cursor.description]
    with gzip.open(sys.stdout.buffer, "wt", newline="", compresslevel=6) as out:
        writer = csv.writer(out)
        if table == "stops":
            i_before, i_after = columns.index("route_before"), columns.index("route_after")
            keep = [i for i in range(len(columns)) if i not in (i_before, i_after)]
            writer.writerow([columns[i] for i in keep] + ["stops_before", "stops_after", "origin", "destination"])
            for row in cursor:
                writer.writerow([row[i] for i in keep] + list(route_summary(row[i_before], row[i_after])))
        else:
            writer.writerow(columns)
            writer.writerows(cursor)


if __name__ == "__main__":
    main()
