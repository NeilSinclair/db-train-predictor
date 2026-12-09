"""Builds one row per arrival or departure, with the D22 band and features.

Every feature uses only what was known before the service day (D22's
cutoff, approximated as "days before the stop's German local date"), so
none of them leaks the outcome. Run ``load.py`` first.

Example::

    $ uv run --group eda python experiments/eda/features.py
"""

import duckdb

from load import connect

# Analysis window, German local dates. 20 Oct was a partial first day and
# stores operators only from 21 Oct (D23); 9 Dec was still in progress.
FIRST_DAY = "2026-10-21"
LAST_DAY = "2026-12-08"

# D22's bands, in order. A stop with no forecast and no cancellation is left
# out; it's 0.2% of arrivals.
BANDS = ["on time", "6-15", "15-30", "30-60", "60+", "cancelled"]
BAND_SQL = """
    CASE WHEN {cancelled} = 1 THEN 'cancelled'
         WHEN {delay} < 6 THEN 'on time'
         WHEN {delay} < 15 THEN '6-15'
         WHEN {delay} < 30 THEN '15-30'
         WHEN {delay} < 60 THEN '30-60'
         ELSE '60+' END
"""


def build_events(conn: duckdb.DuckDBPyConnection, kind: str) -> None:
    """Creates the ``arrivals`` or ``departures`` table with band and features.

    Args:
        conn: A connection to the analysis database.
        kind: ``"arrival"`` or ``"departure"``.
    """
    band = BAND_SQL.format(cancelled=f"{kind}_cancelled", delay=f"{kind}_delay")
    conn.execute(f"""
        CREATE OR REPLACE TEMP TABLE base AS
        SELECT s.*,
               {band} AS band,
               ({kind}_cancelled = 1 OR {kind}_delay >= 6)::INT AS late,
               least(greatest({kind}_delay, 0), 120) AS capped_delay,
               CAST(timezone('Europe/Berlin', planned_{kind}) AS DATE) AS day,
               timezone('Europe/Berlin', planned_{kind}) AS local_planned,
               COALESCE(NULLIF(origin, ''), st.timetable_name) || ' > '
                   || COALESCE(NULLIF(destination, ''), st.timetable_name) AS route,
               category || ' ' || train_number AS train,
               st.municipality_code[1:2] AS state
        FROM stops s JOIN stations st USING (eva)
        WHERE planned_{kind} IS NOT NULL AND category <> 'Bus'
          AND ({kind}_cancelled = 1 OR {kind}_delay IS NOT NULL)
    """)
    # Past-days summaries per group: share late (6+ or cancelled), share
    # cancelled, mean delay capped at 120 min, and runs, over the 7 or 28 days
    # before the service day.
    for name, key in [
        ("train", "train || ', ' || eva"),
        ("route", "route"),
        ("station", "eva"),
        ("state", "state"),
        ("network", "'all'"),
    ]:
        conn.execute(f"""
            CREATE OR REPLACE TEMP TABLE daily_{name} AS
            SELECT {key} AS k, day, COUNT(*) AS n, SUM(late) AS n_late,
                   SUM({kind}_cancelled) AS n_cancel, SUM(capped_delay) AS sum_delay
            FROM base GROUP BY ALL
        """)
        windows = ", ".join(
            f"""SUM(n) OVER w{d} AS {name}_runs_{d}d,
                SUM(n_late) OVER w{d} / SUM(n) OVER w{d} AS {name}_late_{d}d,
                SUM(n_cancel) OVER w{d} / SUM(n) OVER w{d} AS {name}_cancel_{d}d,
                SUM(sum_delay) OVER w{d} / SUM(n) OVER w{d} AS {name}_delay_{d}d"""
            for d in (1, 7, 28)
        )
        conn.execute(f"""
            CREATE OR REPLACE TEMP TABLE past_{name} AS
            SELECT k, day, {windows}
            FROM daily_{name}
            WINDOW {", ".join(
                f"w{d} AS (PARTITION BY k ORDER BY day RANGE BETWEEN INTERVAL {d} DAY PRECEDING "
                "AND INTERVAL 1 DAY PRECEDING)" for d in (1, 7, 28)
            )}
        """)
    # A construction notice valid at the planned time and posted before the
    # service day, i.e. known a day ahead (F23).
    conn.execute(f"""
        CREATE OR REPLACE TEMP TABLE construction AS
        SELECT DISTINCT b.stop_id
        FROM base b JOIN messages m USING (stop_id)
        WHERE m.category = 'BAUARBEITEN'
          AND CAST(timezone('Europe/Berlin', m.message_time) AS DATE) < b.day
          AND (m.valid_from IS NULL OR m.valid_from <= b.planned_{kind})
          AND (m.valid_to IS NULL OR m.valid_to >= b.planned_{kind})
    """)
    conn.execute(f"""
        CREATE OR REPLACE TABLE {kind}s AS
        SELECT b.stop_id, b.day, b.band, b.late, b.{kind}_delay AS delay, b.eva, b.train,
               b.route, b.state,
               b.category, b.operator,
               dayofweek(b.local_planned) AS weekday,
               hour(b.local_planned) AS hour,
               date_diff('minute', b.trip_start, b.planned_{kind}) AS minutes_from_start,
               b.stops_before, b.stops_after, b.stops_before + b.stops_after + 1 AS trip_stops,
               CASE WHEN b.stops_before = 0 THEN 'first' WHEN b.stops_after = 0 THEN 'last'
                    ELSE 'between' END AS position,
               b.coupled,
               date_diff('minute', b.planned_arrival, b.planned_departure) AS dwell,
               COUNT(*) OVER (PARTITION BY b.eva, date_trunc('hour', b.local_planned)) AS station_hour_trains,
               (b.stop_id IN (SELECT stop_id FROM construction))::INT AS construction,
               (b.{kind}_cancelled = 1 AND CAST(timezone('Europe/Berlin', b.{kind}_cancelled_at::TIMESTAMPTZ) AS DATE) < b.day)::INT
                   AS cancelled_day_ahead,
               COLUMNS('^(train|route|station|state|network)_.*_(\\d+)d$')
        FROM base b
        LEFT JOIN past_train pt ON pt.k = b.train || ', ' || b.eva AND pt.day = b.day
        LEFT JOIN past_route pr ON pr.k = b.route AND pr.day = b.day
        LEFT JOIN past_station ps ON ps.k = b.eva AND ps.day = b.day
        LEFT JOIN past_state pa ON pa.k = b.state AND pa.day = b.day
        LEFT JOIN past_network pn ON pn.day = b.day
        WHERE b.day BETWEEN DATE '{FIRST_DAY}' AND DATE '{LAST_DAY}'
    """)


def main() -> None:
    """Builds both tables and prints their sizes and band shares."""
    conn = connect()
    for kind in ("arrival", "departure"):
        build_events(conn, kind)
        print(conn.execute(f"""
            SELECT band, COUNT(*) AS n, ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct
            FROM {kind}s GROUP BY band ORDER BY pct DESC
        """).df().to_string(index=False))
        print()
    conn.close()


if __name__ == "__main__":
    main()
