"""Tests for loading the extracts into DuckDB."""

from conftest import stop


def test_times_load_as_timestamps_even_when_a_column_is_empty(make_db):
    conn = make_db([stop(arrival_delay=None, departure_delay=None)])
    types = dict(conn.execute("SELECT column_name, column_type FROM (DESCRIBE stops)").fetchall())
    assert types["changed_arrival"] == "TIMESTAMP WITH TIME ZONE"
    assert types["arrival_cancelled_at"] == "TIMESTAMP WITH TIME ZONE"


def test_delays_are_minutes_from_the_last_forecast(make_db):
    conn = make_db([stop(arrival_delay=7.5, departure_delay=-1, stop_id="a"),
                    stop(arrival_delay=None, stop_id="b")])
    rows = conn.execute("SELECT arrival_delay, departure_delay FROM stops ORDER BY stop_id").fetchall()
    assert rows == [(7.5, -1.0), (None, 0.0)]


def test_gaps_load_with_their_times(make_db):
    conn = make_db([stop()], gaps=[{"eva": 8000105, "gap_start": "2026-11-20T10:00:00+00:00",
                                    "gap_end": "2026-11-20T10:05:00+00:00"}])
    (minutes,) = conn.execute("SELECT date_diff('minute', gap_start, gap_end) FROM rchg_gaps").fetchone()
    assert minutes == 5


def test_quoted_station_names_with_commas_load(make_db):
    plain = [stop() for _ in range(30_000)]
    conn = make_db(plain + [stop(origin="Rheinhafen, Karlsruhe", stop_id="comma")])
    (origin,) = conn.execute("SELECT origin FROM stops WHERE stop_id = 'comma'").fetchone()
    assert origin == "Rheinhafen, Karlsruhe"
