"""Tunes the trees' settings on the validation days (D29).

Tries random combinations of tree shape and regularisation, each trained
on the training days with early stopping on the validation days, and
ranks them by validation log loss before calibration. The test days are
never looked at here, so the final test score of the chosen settings
stays honest. Results are saved to ``data/model/tuning_<kind>.csv``.

Example::

    $ uv run db-model-tune
"""

import itertools
import random
import time

import pandas as pd
from scipy.special import softmax

from db_model import DATA_DIR, trees
from db_model.features import KINDS
from db_model.load import connect
from db_model.metrics import auc, is_late, late_probability, log_loss
from db_model.split import make_split

GRID = {
    "max_leaf_nodes": [15, 31, 63, 127, 255],
    "min_samples_leaf": [50, 200, 1000, 3000],
    "l2_regularization": [0.0, 1.0, 10.0],
    "max_features": [1.0, 0.5],
}
TRIALS = 16


def candidates(trials: int = TRIALS, seed: int = 0) -> list[dict]:
    """Random settings from ``GRID``, starting with the current ones.

    Args:
        trials: How many settings in total.
        seed: Random seed.

    Returns:
        Full parameter sets for ``trees.fit``, without repeats.
    """
    current = {key: trees.PARAMS.get(key, 1.0) for key in GRID}
    combos = [dict(zip(GRID, values)) for values in itertools.product(*GRID.values())]
    combos = [c for c in combos if c != current]
    picked = [current] + random.Random(seed).sample(combos, min(trials - 1, len(combos)))
    return [{**trees.PARAMS, **c} for c in picked]


def score(params: dict, train: pd.DataFrame, valid: pd.DataFrame) -> dict:
    """Trains with one set of settings and scores it on the validation days.

    Args:
        params: Settings for ``trees.fit``.
        train: Training stops.
        valid: Validation stops.

    Returns:
        The tuned settings, ``iterations``, ``seconds``, and the
        validation ``log_loss`` (bits, before calibration) and ``auc_late``.
    """
    start = time.perf_counter()
    model = trees.fit(train, valid, params)
    probabilities = softmax(model.raw(valid), axis=1)
    return {
        **{key: params[key] for key in GRID},
        "iterations": model.classifier.n_iter_,
        "seconds": round(time.perf_counter() - start, 1),
        "log_loss": log_loss(probabilities, valid["band"]),
        "auc_late": auc(late_probability(probabilities), is_late(valid["band"])),
    }


def tune(frame: pd.DataFrame, settings: list[dict]) -> pd.DataFrame:
    """Scores every candidate on the validation days.

    Args:
        frame: All stops of one kind.
        settings: Parameter sets to try.

    Returns:
        One row per candidate, best validation log loss first.
    """
    part = make_split(frame["day"]).part(frame["day"])
    train, valid = frame[part == "train"], frame[part == "valid"]
    rows = []
    for i, params in enumerate(settings, 1):
        rows.append(score(params, train, valid))
        print(f"  {i}/{len(settings)}: " + ", ".join(f"{k}={v}" for k, v in rows[-1].items()), flush=True)
    return pd.DataFrame(rows).sort_values("log_loss").reset_index(drop=True)


def main() -> None:
    """Tunes arrivals and departures and saves the rankings."""
    conn = connect()
    pd.set_option("display.width", 160)
    for kind in KINDS:
        print(f"=== {kind}s", flush=True)
        frame = conn.execute(f"SELECT * FROM {kind}s").df()
        table = tune(frame, candidates())
        table.to_csv(DATA_DIR / f"tuning_{kind}.csv", index=False)
        print(table.round(4).to_string(), flush=True)
    conn.close()


if __name__ == "__main__":
    main()
