"""Tests for the labelled feature tables.

The service day in most tests is Friday 20 Nov 2026 (CET, UTC+1). The
past-window tests are the leakage guard: a feature must never see the
stop's own day, or the day before it with the default lead of 2 days.
"""

import pandas as pd
import pytest

from conftest import EVA, iso, stop
from db_model.features import FEATURES, band_share_columns, build_events

DAY = "2026-11-20"


def events(conn, kind: str = "arrival", **kwargs) -> pd.DataFrame:
    """Builds the table for ``kind`` and returns it indexed by stop_id.

    Args:
        conn: A connection from ``make_db``.
        kind: ``"arrival"`` or ``"departure"``.
        **kwargs: Passed to ``build_events``.

    Returns:
        The table's rows.
    """
    build_events(conn, kind, **kwargs)
    return conn.execute(f"SELECT * FROM {kind}s").df().set_index("stop_id")


def history(day: str, delay: float | None = 0, **overrides) -> dict:
    """A run of the default train (ICE 100 at Frankfurt) on another day.

    Args:
        day: The date (UTC, 09:00).
        delay: The arrival delay in minutes.
        **overrides: Any other column.

    Returns:
        The stop row.
    """
    return stop(day=day, arrival_delay=delay, **overrides)


# --- Labels -------------------------------------------------------------------

@pytest.mark.parametrize("delay, band", [
    (-3, "on time"), (5.9, "on time"), (6, "6-15"), (14.9, "6-15"), (15, "15-30"),
    (29.9, "15-30"), (30, "30-60"), (59.9, "30-60"), (60, "60+"), (200, "60+"),
])
def test_delay_bands(make_db, delay, band):
    conn = make_db([stop(arrival_delay=delay, stop_id="s")])
    assert events(conn).loc["s", "band"] == band


def test_a_cancellation_is_its_own_band_whatever_the_forecast(make_db):
    conn = make_db([stop(arrival_delay=3, arrival_cancelled=1, arrival_cancelled_at=iso(DAY, "08:00"),
                         stop_id="s")])
    assert events(conn).loc["s", "band"] == "cancelled"


def test_departures_use_the_departure_delay(make_db):
    conn = make_db([stop(arrival_delay=40, departure_delay=2, stop_id="s")])
    assert events(conn, "departure").loc["s", "band"] == "on time"
    assert events(conn, "arrival").loc["s", "band"] == "30-60"


# --- Left out (D27) ---------------------------------------------------------------

def test_buses_and_stops_without_an_outcome_are_left_out(make_db):
    conn = make_db([stop(stop_id="kept"), stop(category="Bus", stop_id="bus"),
                    stop(arrival_delay=None, stop_id="no forecast")])
    assert list(events(conn).index) == ["kept"]


def test_stops_cancelled_before_their_service_day_are_left_out(make_db):
    conn = make_db([
        stop(arrival_cancelled=1, arrival_cancelled_at=iso("2026-11-19", "22:00"), stop_id="day ahead"),
        # 23:30 UTC on the 19th is 00:30 on the 20th in Germany: the same day.
        stop(arrival_cancelled=1, arrival_cancelled_at=iso("2026-11-19", "23:30"), stop_id="same day"),
    ])
    assert list(events(conn).index) == ["same day"]


def test_stops_in_an_rchg_gap_at_their_station_are_left_out(make_db):
    conn = make_db(
        [stop(time="08:55", arrival_delay=10, stop_id="late into the gap"),
         stop(time="09:20", stop_id="after the gap"),
         stop(time="09:05", eva=8011160, stop_id="other station")],
        gaps=[{"eva": EVA, "gap_start": iso(DAY, "09:00"), "gap_end": iso(DAY, "09:10")}],
    )
    assert sorted(events(conn).index) == ["after the gap", "other station"]


def test_stops_in_the_clock_change_hours_are_left_out(make_db):
    conn = make_db([stop(day="2026-10-25", time="01:30", stop_id="repeated hour"),
                    stop(day="2026-10-25", time="06:00", stop_id="morning")])
    assert list(events(conn).index) == ["morning"]


# --- Past windows: the leakage guard ------------------------------------------------

def test_past_windows_end_two_days_before_the_service_day(make_db):
    conn = make_db([
        stop(stop_id="target"),
        history("2026-11-19", 20),  # D-1: not known a day ahead
        history("2026-11-18", 20),  # D-2: in both windows
        history("2026-11-12", 0),   # D-8: first day of the 7-day window
        history("2026-11-11", 20),  # D-9: only in the 28-day window
        history("2026-10-22", 20),  # D-29: first day of the 28-day window
        history("2026-10-21", 20),  # D-30: too old
    ])
    row = events(conn).loc["target"]
    assert (row["train_runs_7d"], row["train_late_7d"]) == (2, 0.5)
    assert (row["train_runs_28d"], row["train_late_28d"]) == (4, 0.75)


def test_a_lead_of_one_day_uses_the_day_before(make_db):
    conn = make_db([stop(stop_id="target"), history("2026-11-19", 20), history("2026-11-12", 0)])
    row = events(conn, lead_days=1).loc["target"]
    assert (row["train_runs_7d"], row["train_late_7d"]) == (1, 1.0)


def test_the_stops_own_day_is_never_used(make_db):
    conn = make_db([stop(time="06:00", arrival_delay=90), stop(time="09:00", stop_id="target")])
    row = events(conn, lead_days=1).loc["target"]
    assert row["train_runs_7d"] == 0
    assert row["station_runs_7d"] == 0


def test_lead_days_below_one_are_refused(make_db):
    conn = make_db([stop()])
    with pytest.raises(ValueError):
        build_events(conn, "arrival", lead_days=0)


def test_without_history_runs_are_zero_and_shares_unknown(make_db):
    conn = make_db([stop(stop_id="target")])
    row = events(conn).loc["target"]
    assert row["train_runs_28d"] == 0
    assert pd.isna(row["train_late_28d"]) and pd.isna(row["train_delay_28d"])


def test_mean_delay_is_capped_and_leaves_out_cancellations(make_db):
    conn = make_db([
        stop(stop_id="target"),
        history("2026-11-18", 200, stop_id="a"),
        history("2026-11-17", -5, stop_id="b"),
        history("2026-11-16", None, arrival_cancelled=1, arrival_cancelled_at=iso("2026-11-16", "08:00")),
    ])
    row = events(conn).loc["target"]
    assert row["train_delay_7d"] == 60  # (120 + 0) / 2
    assert row["train_cancel_7d"] == pytest.approx(1 / 3)
    assert row["train_late_7d"] == pytest.approx(2 / 3)


def test_cancellations_known_a_day_ahead_still_count_in_the_past(make_db):
    conn = make_db([
        stop(stop_id="target"),
        history("2026-11-18", None, arrival_cancelled=1, arrival_cancelled_at=iso("2026-11-16", "08:00")),
    ])
    row = events(conn).loc["target"]
    assert (row["train_runs_7d"], row["train_cancel_7d"]) == (1, 1.0)


def test_groups_count_their_own_runs(make_db):
    conn = make_db([
        stop(stop_id="target"),
        history("2026-11-18", 20, train_number="200"),                   # same route and station
        history("2026-11-18", 20, train_number="300", origin="Basel SBB"),  # same station only
        history("2026-11-18", 20, eva=8011160),                           # same route, other station
    ])
    row = events(conn).loc["target"]
    assert row["train_runs_7d"] == 0
    assert row["route_runs_7d"] == 2
    assert row["station_runs_7d"] == 2


# --- Other features ---------------------------------------------------------------------

def test_time_and_position_features(make_db):
    conn = make_db([stop(stop_id="s")])
    row = events(conn).loc["s"]
    assert row["hour"] == 10  # 09:00 UTC is 10:00 CET
    assert row["weekday"] == 5  # Friday
    assert row["minutes_from_start"] == 120
    assert (row["stops_before"], row["stops_after"], row["trip_stops"]) == (3, 2, 6)
    assert row["position"] == "between"
    assert row["dwell"] == 5
    assert row["route"] == "München Hbf > Berlin Hbf"
    assert row["train"] == f"ICE 100 @ {EVA}"
    assert events(conn, "departure").loc["s", "minutes_from_start"] == 125


def test_the_first_station_names_itself_in_the_route(make_db):
    conn = make_db([stop(stops_before=0, origin="", stop_id="s")])
    row = events(conn, "departure").loc["s"]
    assert row["position"] == "first"
    assert row["route"] == "Frankfurt(Main)Hbf > Berlin Hbf"


def test_trains_that_hour_counts_the_timetable(make_db):
    conn = make_db([
        stop(time="09:00", stop_id="s"), stop(time="09:20"), stop(time="09:40"),
        stop(time="09:50", arrival_delay=None),  # planned, so it counts
        stop(time="09:30", category="Bus"),
        stop(time="10:00"),  # next hour
    ])
    assert events(conn).loc["s", "station_hour_trains"] == 4


def test_every_feature_is_a_column(make_db):
    conn = make_db([stop()])
    assert set(FEATURES) <= set(events(conn).columns)


def test_unknown_kinds_are_refused(make_db):
    conn = make_db([stop()])
    with pytest.raises(ValueError):
        build_events(conn, "platform")


def test_band_shares_of_past_runs_sum_to_one(make_db):
    conn = make_db([
        stop(stop_id="target"),
        history("2026-11-18", 0), history("2026-11-17", 0), history("2026-11-16", 20),
        history("2026-11-15", None, arrival_cancelled=1, arrival_cancelled_at=iso("2026-11-15", "08:00")),
    ])
    row = events(conn).loc["target"]
    shares = [row[c] for c in band_share_columns("train", 7)]
    assert shares == [0.5, 0, 0.25, 0, 0, 0.25]
