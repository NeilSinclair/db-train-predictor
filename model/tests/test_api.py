"""Tests for the local prediction API, over made-up stops and fake models."""

from datetime import date

import pytest
from conftest import EVA
from fastapi.testclient import TestClient
from test_predict import ARRIVAL, BERLIN, DEPARTURE, FakeModel, stops  # noqa: F401 (fixture)

from db_model.api import create_app
from db_model.features import BANDS
from db_model.predict import Predictor


@pytest.fixture
def client(make_db, stops) -> TestClient:
    """A client for the API over the made-up stops, on 1 Dec 2026."""
    predictor = Predictor(make_db(stops), {"departure": FakeModel(DEPARTURE), "arrival": FakeModel(ARRIVAL)})
    return TestClient(create_app(predictor, today=date(2026, 12, 1)))


def test_info_gives_the_range_and_tomorrow_as_the_default(client):
    info = client.get("/api/info").json()
    assert info == {"first_date": "2026-11-18", "last_date": "2026-12-02", "data_until": "2026-11-30",
                    "default_date": "2026-12-02", "bands": BANDS}


def test_stations_lists_names(client):
    names = {s["name"] for s in client.get("/api/stations").json()}
    assert names == {"Frankfurt(Main)Hbf", "Berlin Hbf"}


def test_journeys_returns_trains_with_both_distributions(client):
    response = client.get("/api/journeys", params={"origin": EVA, "destination": BERLIN, "date": "2026-12-02"})
    assert response.status_code == 200
    body = response.json()
    assert body["day"] == "2026-12-02"
    assert body["timetable_day"] == "2026-11-25"
    journey = body["journeys"][0]
    assert journey["train"] == "ICE 100"
    assert [b["probability"] for b in journey["arrival_bands"]] == pytest.approx(ARRIVAL)


def test_journeys_rejects_a_day_out_of_range(client):
    response = client.get("/api/journeys", params={"origin": EVA, "destination": BERLIN, "date": "2026-12-09"})
    assert response.status_code == 400
    assert "Pick a day" in response.json()["detail"]


def test_journeys_rejects_an_unknown_station(client):
    response = client.get("/api/journeys", params={"origin": 1, "destination": BERLIN, "date": "2026-12-02"})
    assert response.status_code == 404


def test_journeys_rejects_a_malformed_date(client):
    response = client.get("/api/journeys", params={"origin": EVA, "destination": BERLIN, "date": "tomorrow"})
    assert response.status_code == 422
