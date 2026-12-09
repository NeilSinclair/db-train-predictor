# Will my train be late?

Predicts how late a Deutsche Bahn train will be, a day or more ahead, as
the chance of each delay band (on time, 6–15, 15–30, 30–60, 60+ minutes,
cancelled) for the departure where you board and the arrival where you get
off.

- `src/db_ml/`: the collector, which runs on the VPS ([docs/deployment.md](docs/deployment.md)).
- `model/`: training and the prediction API, run on the laptop (D28, D31).
- `frontend/`: the React app (D31).
- `docs/`: [decisions](docs/decisions.md), [to do](docs/todo.md),
  [model results](docs/model.md).

## Run the app

It needs the extracts and the trained models in `data/model/` (see D28):

```sh
cd model
uv run db-model-pull --host <vps>   # fresh extracts of the nightly backup
uv run db-model-features            # builds data/model/model.duckdb
uv run db-model-trees               # trains and saves the models
```

Then, in two terminals:

```sh
cd model && uv run db-model-serve      # API on localhost:8000
cd frontend && npm install && npm run dev   # app on localhost:5173
```

A search can be bookmarked, e.g.
`http://localhost:5173/?from=Berlin%20Hbf&to=Hamburg%20Hbf&date=2026-12-10`.

## Tests

```sh
uv run pytest                     # collector
cd model && uv run pytest         # model and API
cd frontend && npm test           # frontend
```
