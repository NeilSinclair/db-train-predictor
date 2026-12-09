"""The local prediction API (D20, D31) that the frontend calls.

Endpoints:

- ``GET /api/info``: the days that can be asked about, and a default.
- ``GET /api/stations``: the stations to pick from.
- ``GET /api/journeys?origin=<eva>&destination=<eva>&date=<YYYY-MM-DD>``:
  the trains between two stations on a day, with band probabilities for
  the departure and the arrival.

It binds to localhost only. Example::

    $ uv run db-model-serve
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Query

from db_model.features import BANDS
from db_model.predict import Predictor

BERLIN = ZoneInfo("Europe/Berlin")


def create_app(predictor: Predictor, today: date | None = None) -> FastAPI:
    """Builds the API around a ready predictor.

    Args:
        predictor: Answers the questions.
        today: Today's German local date, for the default day; the real
            one if None.

    Returns:
        The app.
    """
    app = FastAPI(title="DB delay predictor")

    @app.get("/api/info")
    def info() -> dict:
        """The days that can be asked about, the bands, and a default day."""
        first, last = predictor.date_range
        tomorrow = (today or datetime.now(BERLIN).date()) + timedelta(days=1)
        return {"first_date": first, "last_date": last, "data_until": predictor.last_day,
                "default_date": min(max(tomorrow, first), last), "bands": BANDS}

    @app.get("/api/stations")
    def stations() -> list[dict]:
        """The stations with train departures."""
        return predictor.stations()

    @app.get("/api/journeys")
    def journeys(origin: int, destination: int, day: date = Query(alias="date")) -> dict:
        """The trains from ``origin`` to ``destination`` on ``day``."""
        known = {s["eva"] for s in predictor.stations()}
        unknown = [eva for eva in (origin, destination) if eva not in known]
        if unknown:
            raise HTTPException(404, f"Unknown station {unknown[0]}")
        try:
            return predictor.journeys(origin, destination, day)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

    return app


def main() -> None:
    """Loads the data and models and serves the API on localhost:8000."""
    import uvicorn

    print("Loading data and models...")
    uvicorn.run(create_app(Predictor.from_files()), host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
