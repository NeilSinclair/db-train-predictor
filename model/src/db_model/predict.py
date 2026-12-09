"""Predicts the delay bands of a journey between two collected stations (D25).

A journey is a train's departure at the boarding station plus the same
trip's arrival at a later station (D25). Each gets the band probabilities
of the saved trees model for its kind (D30), from the same features the
model was trained on, built the same way (D28): the stop's own features
and the past 7 and 28 days of its train, route and station, up to two days
before the day asked about.

The collector only fetches plans a few hours ahead (D15), so the data has
no timetable for tomorrow. Trains are taken from the most recent complete
day in the data with the same weekday, and assumed to run again at the
same times (D31). For a day that is itself in the data, its own trains are
used and what actually happened is returned alongside.
"""

import threading
from datetime import date, timedelta
from pathlib import Path

import duckdb
import joblib
import numpy as np
import pandas as pd

from db_model import DATA_DIR
from db_model.features import (
    BANDS, FEATURES, GROUPS, KEYS_SQL, KINDS, LEAD_DAYS, WINDOWS, band_sql, build_history, planned_sql,
    stop_features_sql, window_stats_sql,
)
from db_model.load import DATABASE
from db_model.split import complete_days
from db_model.trees import TreesModel


def timetable_change(year: int) -> date:
    """DB's yearly timetable change: the second Sunday of December.

    Args:
        year: The year.

    Returns:
        The date the new timetable starts.
    """
    first = date(year, 12, 1)
    first_sunday = first + timedelta(days=(6 - first.weekday()) % 7)
    return first_sunday + timedelta(days=7)


class Predictor:
    """Finds journeys and predicts their bands, from one database connection.

    The connection's daily counts are built once, when the predictor is
    made. DuckDB connections aren't safe to share between threads, so every
    query holds a lock.

    Attributes:
        first_day: The first complete day in the data.
        last_day: The last complete day in the data.
    """

    def __init__(self, conn: duckdb.DuckDBPyConnection, models: dict[str, TreesModel],
                 lead_days: int = LEAD_DAYS):
        """Builds the daily counts the past-window features need.

        Args:
            conn: A connection with ``stops``, ``stations`` and ``rchg_gaps``
                (``load``), and a UTC session time zone.
            models: The fitted model for each of ``KINDS``.
            lead_days: As in ``features.build_events``; must match training.
        """
        self.conn = conn
        self.models = models
        self.lead_days = lead_days
        self._lock = threading.Lock()
        for kind in KINDS:
            build_history(conn, kind, prefix=f"{kind}_")
            conn.execute(f"DROP TABLE {kind}_outcomes")
        conn.execute(r"""
            CREATE OR REPLACE TEMP TABLE timetable AS
            SELECT stop_id, regexp_replace(stop_id, '-[0-9]+$', '') AS trip, eva, stops_before,
                   planned_departure, planned_arrival,
                   CAST(timezone('Europe/Berlin', planned_departure) AS DATE) AS departure_day
            FROM stops
            WHERE COALESCE(category, '') <> 'Bus'
        """)
        counts = conn.execute("""
            SELECT departure_day, COUNT(*) FROM timetable
            WHERE departure_day IS NOT NULL GROUP BY ALL
        """).fetchall()
        days = pd.Series(np.repeat([d for d, _ in counts], [n for _, n in counts]))
        self.first_day, self.last_day = complete_days(days)

    @classmethod
    def from_files(cls, database: Path = DATABASE, data_dir: Path = DATA_DIR) -> "Predictor":
        """Opens the local database read-only and loads the saved models.

        Args:
            database: The DuckDB file ``load`` built.
            data_dir: The folder holding ``trees_<kind>.joblib``.

        Returns:
            A ready predictor.
        """
        conn = duckdb.connect(str(database), read_only=True)
        conn.execute("SET TimeZone = 'UTC'")
        models = {kind: joblib.load(data_dir / f"trees_{kind}.joblib") for kind in KINDS}
        return cls(conn, models)

    @property
    def date_range(self) -> tuple[date, date]:
        """The days that can be asked about.

        From the first day whose 28-day windows lie wholly in the data, to
        the last day whose windows end on or before the last complete day.
        """
        return (self.first_day + timedelta(days=self.lead_days + max(WINDOWS) - 1),
                self.last_day + timedelta(days=self.lead_days))

    def stations(self) -> list[dict]:
        """The stations with train departures, by name.

        Returns:
            Dicts with ``eva`` and ``name``.
        """
        with self._lock:
            rows = self.conn.execute("""
                SELECT st.eva, st.timetable_name FROM stations st
                WHERE EXISTS (SELECT 1 FROM timetable t
                              WHERE t.eva = st.eva AND t.planned_departure IS NOT NULL)
                ORDER BY st.timetable_name
            """).fetchall()
        return [{"eva": eva, "name": name} for eva, name in rows]

    def timetable_day(self, day: date) -> date:
        """The day whose trains stand in for ``day``'s.

        Args:
            day: The day asked about.

        Returns:
            ``day`` itself if it's a complete day in the data, otherwise the
            latest complete day before it with the same weekday.
        """
        if self.first_day <= day <= self.last_day:
            return day
        return self.last_day - timedelta(days=(self.last_day.weekday() - day.weekday()) % 7)

    def journeys(self, origin: int, destination: int, day: date) -> dict:
        """Finds the trains from ``origin`` to ``destination`` and predicts them.

        Args:
            origin: EVA number of the boarding station.
            destination: EVA number of the station to get off at.
            day: The German local day of the departure.

        Returns:
            ``day``, ``timetable_day``, ``notes`` (strings for the user) and
            ``journeys``, by departure time. Each journey has ``train``,
            ``category``, ``number``, ``towards``, ``departure`` and
            ``arrival`` (local ISO times on ``day``), ``minutes``,
            ``departure_bands`` and ``arrival_bands`` (probability per band
            in ``BANDS`` order), and ``actual`` (each stop's band, or None)
            when ``day`` is in the data.

        Raises:
            ValueError: If ``day`` is outside ``date_range`` or the stations
                are the same.
        """
        first, last = self.date_range
        if not first <= day <= last:
            raise ValueError(f"Pick a day from {first} to {last}")
        if origin == destination:
            raise ValueError("Pick two different stations")
        source = self.timetable_day(day)
        shift = (day - source).days
        with self._lock:
            pairs = self.conn.execute("""
                SELECT o.stop_id AS departure_stop, d.stop_id AS arrival_stop
                FROM timetable o JOIN timetable d ON d.trip = o.trip AND d.stops_before > o.stops_before
                WHERE o.eva = ? AND d.eva = ? AND o.departure_day = ?
                  AND o.planned_departure IS NOT NULL AND d.planned_arrival IS NOT NULL
                ORDER BY o.planned_departure, d.planned_arrival
            """, [origin, destination, source]).df()
            if pairs.empty:
                return {"day": day, "timetable_day": source, "notes": self._notes(day, source), "journeys": []}
            stops = {
                "departure": self._stops(pairs["departure_stop"].tolist(), "departure", day, shift),
                "arrival": self._stops(pairs["arrival_stop"].tolist(), "arrival", day, shift),
            }
        probabilities = {kind: dict(zip(stops[kind]["stop_id"], self.models[kind].predict(stops[kind])))
                         for kind in KINDS}
        rows = {kind: stops[kind].set_index("stop_id") for kind in KINDS}
        journeys = []
        for dep_id, arr_id in pairs.itertuples(index=False):
            dep, arr = rows["departure"].loc[dep_id], rows["arrival"].loc[arr_id]
            journeys.append({
                "train": f"{_text(dep['category']) or ''} {_text(dep['train_number']) or ''}".strip(),
                "category": _text(dep["category"]),
                "number": _text(dep["train_number"]),
                "towards": _text(dep["destination"]),
                "departure": dep["local_planned"].isoformat(),
                "arrival": arr["local_planned"].isoformat(),
                "minutes": int((arr["local_planned"] - dep["local_planned"]).total_seconds() // 60),
                "departure_bands": _bands(probabilities["departure"][dep_id]),
                "arrival_bands": _bands(probabilities["arrival"][arr_id]),
                "actual": ({"departure": _text(dep["actual"]), "arrival": _text(arr["actual"])}
                           if shift == 0 else None),
            })
        return {"day": day, "timetable_day": source, "notes": self._notes(day, source), "journeys": journeys}

    def _stops(self, stop_ids: list[str], kind: str, day: date, shift: int) -> pd.DataFrame:
        """Builds the model's input for stops, moved to ``day``.

        Args:
            stop_ids: The stops on the timetable day.
            kind: ``"arrival"`` or ``"departure"``.
            day: The day asked about.
            shift: Days from the timetable day to ``day``.

        Returns:
            One row per stop with ``stop_id``, ``FEATURES``, ``train_number``,
            ``destination``, ``local_planned`` (on ``day``) and ``actual``.
        """
        lead, longest = self.lead_days, max(WINDOWS)
        self.conn.execute(f"""
            CREATE OR REPLACE TEMP TABLE asked AS
            SELECT s.*, CAST(? AS DATE) AS day,
                   timezone('Europe/Berlin', s.planned_{kind}) AS source_local,
                   timezone('Europe/Berlin', s.planned_{kind}) + INTERVAL ({shift}) DAY AS local_planned,
                   CASE WHEN s.{kind}_cancelled = 1 OR s.{kind}_delay IS NOT NULL
                        THEN {band_sql(kind)} END AS actual,
                   {KEYS_SQL}
            FROM stops s LEFT JOIN stations st USING (eva)
            WHERE s.stop_id IN (SELECT unnest(?))
        """, [day, stop_ids])
        frame = self.conn.execute(f"""
            WITH planned AS ({planned_sql(kind)})
            SELECT o.stop_id, o.train_number, o.destination, o.local_planned, o.actual,
                   {stop_features_sql(kind)}
            FROM asked o
            LEFT JOIN planned p ON p.eva = o.eva AND p.hour_start = date_trunc('hour', o.source_local)
        """).df()
        for group, key in GROUPS.items():
            stats = ", ".join(
                window_stats_sql(group, d, f"FILTER (WHERE h.day BETWEEN o.day - {lead + d - 1} AND o.day - {lead})")
                for d in WINDOWS
            )
            past = self.conn.execute(f"""
                SELECT o.stop_id, {stats}
                FROM asked o LEFT JOIN {kind}_daily_{group} h
                  ON h.k = o.{key} AND h.day BETWEEN o.day - {lead + longest - 1} AND o.day - {lead}
                GROUP BY o.stop_id
            """).df()
            frame = frame.merge(past, on="stop_id", how="left")
        return frame[["stop_id", "train_number", "destination", "local_planned", "actual", *FEATURES]]

    def _notes(self, day: date, source: date) -> list[str]:
        """Explains where the trains came from.

        Args:
            day: The day asked about.
            source: The timetable day used.

        Returns:
            Sentences for the user.
        """
        if day == source:
            return ["This day is already in the data, so what actually happened is shown too."]
        notes = [f"Trains are taken from {source:%A %-d %B}, assuming the same ones run again."]
        change = timetable_change(source.year)
        if source < change <= day:
            notes.append(f"DB's new timetable starts on {change:%-d %B}, so some trains may differ.")
        return notes


def _bands(probabilities: np.ndarray) -> list[dict]:
    """Pairs each band with its probability.

    Args:
        probabilities: One value per band, in ``BANDS`` order.

    Returns:
        Dicts with ``band`` and ``probability``.
    """
    return [{"band": band, "probability": float(p)} for band, p in zip(BANDS, probabilities)]


def _text(value: object) -> str | None:
    """A text value from a frame, with missing and empty values as None.

    Args:
        value: A cell, possibly None or NaN.

    Returns:
        The text, or None.
    """
    return None if value is None or pd.isna(value) or value == "" else str(value)
