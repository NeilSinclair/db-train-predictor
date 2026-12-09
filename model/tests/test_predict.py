"""Tests for finding journeys and predicting them, on made-up stops."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from conftest import EVA, iso, stop

from db_model.features import BANDS, FEATURES, build_events
from db_model.predict import Predictor, timetable_change

BERLIN = 8011160
FIRST = date(2026, 10, 20)
DAYS = 42  # 20 Oct to 30 Nov 2026


class FakeModel:
    """Stands in for a fitted model: fixed probabilities, and keeps its input."""

    def __init__(self, probabilities: list[float]):
        """Sets the probabilities every stop gets.

        Args:
            probabilities: One per band.
        """
        self.probabilities = np.array(probabilities)
        self.frames: list[pd.DataFrame] = []

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        """Returns the fixed probabilities for every stop.

        Args:
            frame: Stops with the columns in ``FEATURES``.

        Returns:
            One row per stop.
        """
        self.frames.append(frame.copy())
        return np.tile(self.probabilities, (len(frame), 1))


DEPARTURE = [0.7, 0.1, 0.1, 0.05, 0.03, 0.02]
ARRIVAL = [0.5, 0.2, 0.1, 0.1, 0.05, 0.05]


def trip(day: date, number: str, origin: int, destination: int, time: str, delay: float) -> list[dict]:
    """Two stops of one trip: a departure at ``origin``, an arrival later at ``destination``.

    Args:
        day: The UTC date.
        number: The train number.
        origin: EVA of the first of the two stops.
        destination: EVA of the second.
        time: Planned UTC arrival at ``origin`` (departure 5 minutes later);
            the train reaches ``destination`` 4 hours later.
        delay: Minutes late at both stops.

    Returns:
        Two ``stops`` rows.
    """
    d, code = day.isoformat(), day.strftime("%y%m%d") + "0600"
    hour = int(time[:2]) + 4
    common = {"category": "ICE", "train_number": number, "trip_start": iso(d, "06:00"),
              "origin": "Basel SBB", "destination": "Hamburg-Altona"}
    return [
        stop(d, time, delay, delay, stop_id=f"{number}-{code}-3", eva=origin,
             stops_before=2, stops_after=5, **common),
        stop(d, f"{hour:02d}{time[2:]}", delay, delay, stop_id=f"{number}-{code}-7", eva=destination,
             stops_before=6, stops_after=1, **common),
    ]


@pytest.fixture
def stops() -> list[dict]:
    """Six weeks of one train each way between Frankfurt and Berlin."""
    rows = []
    for i in range(DAYS):
        day = FIRST + timedelta(days=i)
        rows += trip(day, "100", EVA, BERLIN, "08:00", delay=i % 20)
        rows += trip(day, "101", BERLIN, EVA, "14:00", delay=(3 * i) % 25)
    return rows


@pytest.fixture
def predictor(make_db, stops) -> Predictor:
    """A predictor over the made-up stops, with fake models."""
    conn = make_db(stops)
    return Predictor(conn, {"departure": FakeModel(DEPARTURE), "arrival": FakeModel(ARRIVAL)})


def test_timetable_change_is_the_second_sunday_of_december():
    assert timetable_change(2026) == date(2026, 12, 13)
    assert timetable_change(2027) == date(2027, 12, 12)


def test_date_range_needs_full_windows_and_ends_two_days_after_the_data(predictor):
    assert (predictor.first_day, predictor.last_day) == (FIRST, date(2026, 11, 30))
    assert predictor.date_range == (FIRST + timedelta(days=29), date(2026, 12, 2))


def test_stations_lists_stations_with_departures(predictor):
    assert {s["eva"] for s in predictor.stations()} == {EVA, BERLIN}


def test_a_day_after_the_data_uses_the_same_weekday_a_week_or_more_before(predictor):
    assert predictor.timetable_day(date(2026, 12, 2)) == date(2026, 11, 25)  # Wednesdays
    assert predictor.timetable_day(date(2026, 12, 1)) == date(2026, 11, 24)
    assert predictor.timetable_day(date(2026, 11, 20)) == date(2026, 11, 20)


def test_journeys_finds_only_trains_going_the_right_way(predictor):
    result = predictor.journeys(EVA, BERLIN, date(2026, 12, 2))
    assert [j["train"] for j in result["journeys"]] == ["ICE 100"]
    back = predictor.journeys(BERLIN, EVA, date(2026, 12, 2))
    assert [j["train"] for j in back["journeys"]] == ["ICE 101"]


def test_journeys_moves_the_timetable_day_to_the_day_asked(predictor):
    result = predictor.journeys(EVA, BERLIN, date(2026, 12, 2))
    journey = result["journeys"][0]
    assert result["timetable_day"] == date(2026, 11, 25)
    # 08:05 and 12:00 UTC are 09:05 and 13:00 in Berlin in winter.
    assert journey["departure"] == "2026-12-02T09:05:00"
    assert journey["arrival"] == "2026-12-02T13:00:00"
    assert journey["minutes"] == 235
    assert journey["towards"] == "Hamburg-Altona"
    assert journey["actual"] is None
    assert "Wednesday 25 November" in result["notes"][0]


def test_journeys_returns_each_kinds_probabilities_by_band(predictor):
    journey = predictor.journeys(EVA, BERLIN, date(2026, 12, 2))["journeys"][0]
    assert [b["band"] for b in journey["departure_bands"]] == BANDS
    assert [b["probability"] for b in journey["departure_bands"]] == pytest.approx(DEPARTURE)
    assert [b["probability"] for b in journey["arrival_bands"]] == pytest.approx(ARRIVAL)


def test_a_day_in_the_data_shows_what_happened(predictor):
    # Day index 30 (19 Nov): 10 minutes late at both stops.
    result = predictor.journeys(EVA, BERLIN, date(2026, 11, 19))
    assert result["journeys"][0]["actual"] == {"departure": "6-15", "arrival": "6-15"}
    assert "actually happened" in result["notes"][0]


def test_features_match_the_training_rows_for_a_day_in_the_data(make_db, stops):
    conn = make_db(stops)
    models = {"departure": FakeModel(DEPARTURE), "arrival": FakeModel(ARRIVAL)}
    predictor = Predictor(conn, models)
    predictor.journeys(EVA, BERLIN, date(2026, 11, 25))
    for kind in ("departure", "arrival"):
        build_events(conn, kind)
        asked = models[kind].frames[-1]
        trained = conn.execute(f"SELECT * FROM {kind}s WHERE stop_id = ?", [asked["stop_id"][0]]).df()
        for column in FEATURES:
            got, want = asked[column][0], trained[column][0]
            if pd.isna(want):
                assert pd.isna(got), column
            else:
                assert got == pytest.approx(want) if isinstance(want, float) else got == want, column


def test_past_windows_end_two_days_before_the_day_asked(predictor):
    predictor.journeys(EVA, BERLIN, date(2026, 12, 2))
    asked = predictor.models["departure"].frames[-1]
    # The 7 days up to 30 Nov hold 7 runs; up to 28 days are in the data.
    assert asked["train_runs_7d"][0] == 7
    assert asked["train_runs_28d"][0] == 28
    assert asked["weekday"][0] == 3


def test_the_timetable_change_is_mentioned_when_it_falls_in_between(make_db):
    rows = []
    for i in range(41):  # 1 Nov to 11 Dec
        rows += trip(date(2026, 11, 1) + timedelta(days=i), "100", EVA, BERLIN, "08:00", delay=0)
    predictor = Predictor(make_db(rows), {"departure": FakeModel(DEPARTURE), "arrival": FakeModel(ARRIVAL)})
    notes = predictor.journeys(EVA, BERLIN, date(2026, 12, 12))["notes"]  # from Sat 5 Dec
    assert not any("new timetable" in n for n in notes)
    notes = predictor.journeys(EVA, BERLIN, date(2026, 12, 13))["notes"]  # from Sun 6 Dec
    assert any("13 December" in n for n in notes)


def test_journeys_rejects_days_out_of_range_and_the_same_station(predictor):
    with pytest.raises(ValueError, match="Pick a day"):
        predictor.journeys(EVA, BERLIN, date(2026, 12, 3))
    with pytest.raises(ValueError, match="Pick a day"):
        predictor.journeys(EVA, BERLIN, date(2026, 11, 1))
    with pytest.raises(ValueError, match="different"):
        predictor.journeys(EVA, EVA, date(2026, 12, 2))


def test_no_trains_gives_an_empty_list(predictor):
    assert predictor.journeys(EVA, 8000261, date(2026, 12, 2))["journeys"] == []
