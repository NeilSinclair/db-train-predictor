"""Builds one labelled row per arrival or departure, with day-ahead features.

The label is the stop's delay band (D22), from DB's last forecast (D26,
D27). Every feature is known a day ahead (D28): the past-window features
for a stop on German local day D use only days up to D - ``lead_days``,
which with the default of 2 ends at least 24 hours before the stop.

Left out of the rows, as D27 decided: buses; stops with neither a forecast
nor a cancellation; stops cancelled before their service day (the app shows
those as cancelled); stops whose event falls in an ``/rchg`` gap at their
station (D26); and stops planned in the clock-change hours of 25 Oct 2026,
whose forecasts are an hour off. Past windows are built from the same rows,
plus the stops cancelled before their service day.

Example::

    $ uv run db-model-features
"""

import duckdb

from db_model.load import connect, load

# D22's bands, in order. "cancelled" means that arrival or departure was.
BANDS = ["on time", "6-15", "15-30", "30-60", "60+", "cancelled"]
KINDS = ("arrival", "departure")
LEAD_DAYS = 2
WINDOWS = (7, 28)
# Past-window feature groups and the ``outcomes`` column each groups by:
# the train at this station (F3), the route from first to last station
# (F4, F21), and the station (F11).
GROUPS = {"train": "train_key", "route": "route", "station": "station_key"}
# UTC periods whose forecasts can't be trusted. 23:00-03:00 UTC around the
# clock change of 25 Oct 2026: change entries carry no planned time, so a
# forecast in the repeated hour was resolved against the fetch time (eda.md).
BAD_PERIODS = [("2026-10-24 23:00:00+00", "2026-10-25 03:00:00+00")]
# Column-name parts for the share of past runs in each band except
# "cancelled", whose share is the ``cancel`` column.
BAND_SLUGS = {"on time": "ontime", "6-15": "6_15", "15-30": "15_30", "30-60": "30_60", "60+": "60plus"}


def band_share_columns(group: str, days: int) -> list[str]:
    """Names one window's per-band shares, in ``BANDS`` order.

    Args:
        group: A key of ``GROUPS``.
        days: One of ``WINDOWS``.

    Returns:
        Six column names; they sum to 1 where the group has past runs.
    """
    return [f"{group}_band_{slug}_{days}d" for slug in BAND_SLUGS.values()] + [f"{group}_cancel_{days}d"]


def past_window_columns(group: str) -> list[str]:
    """Names the past-window features of one group.

    Args:
        group: A key of ``GROUPS``.

    Returns:
        The column names, e.g. ``train_late_28d``.
    """
    return [
        c for d in WINDOWS
        for c in [f"{group}_{stat}_{d}d" for stat in ("runs", "late", "delay")] + band_share_columns(group, d)
    ]


FEATURES = [
    "eva", "category", "operator", "weekday", "hour", "minutes_from_start",
    "stops_before", "stops_after", "trip_stops", "position", "dwell", "coupled",
    "station_hour_trains",
    *[c for g in GROUPS for c in past_window_columns(g)],
]


def band_sql(kind: str, alias: str = "s") -> str:
    """SQL for a stop's band, as in ``BANDS``.

    Args:
        kind: ``"arrival"`` or ``"departure"``.
        alias: The alias of the ``stops`` row.

    Returns:
        A CASE expression; '60+' when there is no forecast either.
    """
    return f"""CASE WHEN {alias}.{kind}_cancelled = 1 THEN 'cancelled'
                    WHEN {alias}.{kind}_delay < 6 THEN 'on time'
                    WHEN {alias}.{kind}_delay < 15 THEN '6-15'
                    WHEN {alias}.{kind}_delay < 30 THEN '15-30'
                    WHEN {alias}.{kind}_delay < 60 THEN '30-60'
                    ELSE '60+' END"""


# The keys the past-window groups use, from a ``stops`` row ``s`` and its
# ``stations`` row ``st``.
KEYS_SQL = """COALESCE(s.category, '') || ' ' || COALESCE(s.train_number, '') || ' @ '
                   || CAST(s.eva AS VARCHAR) AS train_key,
               CAST(s.eva AS VARCHAR) AS station_key,
               COALESCE(NULLIF(s.origin, ''), st.timetable_name, CAST(s.eva AS VARCHAR)) || ' > '
                   || COALESCE(NULLIF(s.destination, ''), st.timetable_name, CAST(s.eva AS VARCHAR))
                   AS route"""


def stop_features_sql(kind: str) -> str:
    """SQL for the features of the stop itself (everything but past windows).

    Args:
        kind: ``"arrival"`` or ``"departure"``.

    Returns:
        A select list over ``o`` (a ``stops`` row with ``local_planned``,
        its planned time in German local time) and ``p`` (the ``planned``
        count of trains at its station and local hour).
    """
    return f"""o.eva, o.category, o.operator,
               isodow(o.local_planned) AS weekday,
               hour(o.local_planned) AS hour,
               date_diff('minute', o.trip_start, o.planned_{kind}) AS minutes_from_start,
               o.stops_before, o.stops_after, o.stops_before + o.stops_after + 1 AS trip_stops,
               CASE WHEN o.stops_before = 0 THEN 'first' WHEN o.stops_after = 0 THEN 'last'
                    ELSE 'between' END AS position,
               date_diff('minute', o.planned_arrival, o.planned_departure) AS dwell,
               o.coupled,
               p.n AS station_hour_trains"""


def planned_sql(kind: str) -> str:
    """SQL for the number of trains planned at each station and local hour.

    Args:
        kind: ``"arrival"`` or ``"departure"``.

    Returns:
        A query with ``eva``, ``hour_start`` (local) and ``n``.
    """
    return f"""SELECT eva, date_trunc('hour', timezone('Europe/Berlin', planned_{kind})) AS hour_start,
                   COUNT(*) AS n
            FROM stops
            WHERE planned_{kind} IS NOT NULL AND COALESCE(category, '') <> 'Bus'
            GROUP BY ALL"""


def window_stats_sql(group: str, days: int, frame: str) -> str:
    """SQL for one past window's features, as aggregates over daily counts.

    Args:
        group: A key of ``GROUPS``.
        days: One of ``WINDOWS``.
        frame: What follows each aggregate, e.g. ``OVER w7`` or
            ``FILTER (WHERE ...)``.

    Returns:
        A select list naming the columns ``past_window_columns`` lists.
    """
    return f"""COALESCE(SUM(n) {frame}, 0) AS {group}_runs_{days}d,
                SUM(n_late) {frame} / SUM(n) {frame} AS {group}_late_{days}d,
                SUM(n_cancel) {frame} / SUM(n) {frame} AS {group}_cancel_{days}d,
                SUM(sum_delay) {frame} / NULLIF(SUM(n_delay) {frame}, 0) AS {group}_delay_{days}d,
                {", ".join(f"SUM(n_{s}) {frame} / SUM(n) {frame} AS {group}_band_{s}_{days}d"
                           for s in BAND_SLUGS.values())}"""


def build_history(conn: duckdb.DuckDBPyConnection, kind: str, prefix: str = "") -> None:
    """Creates the stops with a usable outcome and their daily counts.

    Makes the temporary tables ``<prefix>outcomes`` (every stop with a
    usable outcome, including those cancelled before their service day,
    which only the past windows use) and ``<prefix>daily_<group>`` for each
    of ``GROUPS`` (per key ``k`` and ``day``: runs, late runs,
    cancellations, delays and runs per band).

    Args:
        conn: An open connection with ``stops``, ``stations`` and
            ``rchg_gaps``.
        kind: ``"arrival"`` or ``"departure"``.
        prefix: Prepended to the table names, so both kinds can coexist.

    Raises:
        ValueError: If ``kind`` is invalid.
    """
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, not {kind!r}")
    bad = " OR ".join(
        f"s.planned_{kind} BETWEEN TIMESTAMPTZ '{start}' AND TIMESTAMPTZ '{end}'"
        for start, end in BAD_PERIODS
    )
    conn.execute(f"""
        CREATE OR REPLACE TEMP TABLE {prefix}outcomes AS
        SELECT s.*,
               CAST(timezone('Europe/Berlin', s.planned_{kind}) AS DATE) AS day,
               timezone('Europe/Berlin', s.planned_{kind}) AS local_planned,
               {band_sql(kind)} AS band,
               (s.{kind}_cancelled = 1 OR s.{kind}_delay >= 6)::INT AS late,
               CASE WHEN s.{kind}_cancelled = 0
                    THEN least(greatest(s.{kind}_delay, 0), 120) END AS capped_delay,
               (s.{kind}_cancelled = 1
                AND CAST(timezone('Europe/Berlin', s.{kind}_cancelled_at) AS DATE)
                    < CAST(timezone('Europe/Berlin', s.planned_{kind}) AS DATE))::INT
                   AS cancelled_day_ahead,
               {KEYS_SQL}
        FROM stops s LEFT JOIN stations st USING (eva)
        WHERE s.planned_{kind} IS NOT NULL
          AND COALESCE(s.category, '') <> 'Bus'
          AND (s.{kind}_cancelled = 1 OR s.{kind}_delay IS NOT NULL)
          AND NOT ({bad})
          AND NOT EXISTS (
              SELECT 1 FROM rchg_gaps g
              WHERE g.eva = s.eva
                AND COALESCE(s.changed_{kind}, s.planned_{kind}) BETWEEN g.gap_start AND g.gap_end)
    """)
    for group, key in GROUPS.items():
        conn.execute(f"""
            CREATE OR REPLACE TEMP TABLE {prefix}daily_{group} AS
            SELECT {key} AS k, day, COUNT(*) AS n, SUM(late) AS n_late,
                   SUM({kind}_cancelled) AS n_cancel,
                   SUM(capped_delay) AS sum_delay, COUNT(capped_delay) AS n_delay,
                   {", ".join(f"SUM((band = '{b}')::INT) AS n_{s}" for b, s in BAND_SLUGS.items())}
            FROM {prefix}outcomes GROUP BY ALL
        """)


def build_events(conn: duckdb.DuckDBPyConnection, kind: str, lead_days: int = LEAD_DAYS) -> None:
    """Creates the ``arrivals`` or ``departures`` table.

    Needs the ``stops``, ``stations`` and ``rchg_gaps`` tables from
    ``load``. The table has ``stop_id``, ``day`` (German local date),
    ``band``, ``delay``, ``train`` (train number at this station) and
    ``route`` for grouping, and the columns in ``FEATURES``.

    Args:
        conn: An open connection.
        kind: ``"arrival"`` or ``"departure"``.
        lead_days: How many days before a stop's service day the past
            windows end; 1 would use the whole day before.

    Raises:
        ValueError: If ``kind`` or ``lead_days`` is invalid.
    """
    if lead_days < 1:
        raise ValueError("lead_days must be at least 1, or the features see the outcome")
    build_history(conn, kind)
    for group in GROUPS:
        frames = ", ".join(
            f"w{d} AS (PARTITION BY k ORDER BY day RANGE BETWEEN "
            f"INTERVAL {lead_days + d - 1} DAY PRECEDING AND INTERVAL {lead_days} DAY PRECEDING)"
            for d in WINDOWS
        )
        stats = ", ".join(window_stats_sql(group, d, f"OVER w{d}") for d in WINDOWS)
        conn.execute(f"""
            CREATE OR REPLACE TEMP TABLE past_{group} AS
            SELECT k, day, {stats} FROM daily_{group} WINDOW {frames}
        """)
    joins = "\n".join(
        f"LEFT JOIN past_{group} p_{group} ON p_{group}.k = o.{key} AND p_{group}.day = o.day"
        for group, key in GROUPS.items()
    )
    past = ", ".join(f"p_{g}.{c}" for g in GROUPS for c in past_window_columns(g))
    conn.execute(f"""
        CREATE OR REPLACE TABLE {kind}s AS
        WITH planned AS ({planned_sql(kind)})
        SELECT o.stop_id, o.day, o.band, o.{kind}_delay AS delay, o.train_key AS train, o.route,
               {stop_features_sql(kind)},
               {past}
        FROM outcomes o
        LEFT JOIN planned p ON p.eva = o.eva AND p.hour_start = date_trunc('hour', o.local_planned)
        {joins}
        WHERE o.cancelled_day_ahead = 0
    """)


def main() -> None:
    """Loads the extracts, builds both tables and prints their band shares."""
    conn = connect()
    load(conn)
    for kind in KINDS:
        build_events(conn, kind)
        print(f"--- {kind}s")
        print(conn.execute(f"""
            SELECT band, COUNT(*) AS n, ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct
            FROM {kind}s GROUP BY band ORDER BY pct DESC
        """).df().to_string(index=False))
    conn.close()


if __name__ == "__main__":
    main()
