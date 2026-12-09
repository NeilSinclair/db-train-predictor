"""The baseline the real model has to beat: each train's own record.

For a stop, the baseline predicts the band shares of the same train at the
same station over the past 28 days (``train_band_*_28d``), pulled towards
the overall shares of the training days. A train with ``n`` past runs gets

    p = (n * its own shares + k * overall shares) / (n + k)

so a train with few runs leans on the overall shares and one with many
leans on its own record. ``k`` is chosen on the validation days. Needs the
tables from ``db-model-features``.

Example::

    $ uv run db-model-baseline
"""

import numpy as np
import pandas as pd

from db_model.features import BANDS, KINDS, band_share_columns
from db_model.load import connect
from db_model.metrics import calibration, log_loss, summary
from db_model.split import make_split

GROUP, DAYS = "train", 28
STRENGTHS = (0.5, 1, 2, 3, 5, 8, 12, 20, 30, 50)


def band_shares(bands: pd.Series) -> np.ndarray:
    """The share of stops in each band.

    Args:
        bands: Band names.

    Returns:
        One share per band, in ``BANDS`` order.
    """
    return bands.value_counts(normalize=True).reindex(BANDS, fill_value=0).to_numpy()


def predict(frame: pd.DataFrame, prior: np.ndarray, strength: float) -> np.ndarray:
    """The baseline's band probabilities.

    Args:
        frame: Stops with ``train_runs_28d`` and the 28-day band shares.
        prior: The overall band shares.
        strength: ``k``: how many runs' worth of weight the prior gets.

    Returns:
        One row per stop, one column per band.
    """
    runs = frame[f"{GROUP}_runs_{DAYS}d"].fillna(0).to_numpy(dtype=float)[:, None]
    shares = frame[band_share_columns(GROUP, DAYS)].fillna(0).to_numpy(dtype=float)
    return (runs * shares + strength * prior) / (runs + strength)


def fit_strength(frame: pd.DataFrame, prior: np.ndarray,
                 candidates: tuple[float, ...] = STRENGTHS) -> tuple[float, dict[float, float]]:
    """Picks the strength with the lowest log loss.

    Args:
        frame: The validation stops, with ``band``.
        prior: The overall band shares.
        candidates: Strengths to try.

    Returns:
        The best strength, and the log loss of each candidate.
    """
    losses = {k: log_loss(predict(frame, prior, k), frame["band"]) for k in candidates}
    return min(losses, key=losses.get), losses


def evaluate(frame: pd.DataFrame) -> dict:
    """Fits and scores the baseline on one kind of stop.

    Args:
        frame: All stops of one kind, with ``day``, ``band`` and the
            28-day train features.

    Returns:
        ``split``, ``strength``, ``losses`` (validation log loss per
        strength), ``reference`` and ``baseline`` (test summaries),
        ``calibration`` (test, baseline), ``bands`` (test: mean predicted
        and observed share per band) and ``no_history`` (share of test
        stops whose train has no past runs).
    """
    split = make_split(frame["day"])
    part = split.part(frame["day"])
    train, valid, test = (frame[part == name] for name in ("train", "valid", "test"))
    prior = band_shares(train["band"])
    strength, losses = fit_strength(valid, prior)
    probabilities = predict(test, prior, strength)
    return {
        "split": split,
        "strength": strength,
        "losses": losses,
        "reference": summary(np.tile(prior, (len(test), 1)), test["band"], prior),
        "baseline": summary(probabilities, test["band"], prior),
        "calibration": calibration(probabilities, test["band"]),
        "bands": pd.DataFrame({"predicted": probabilities.mean(axis=0),
                               "observed": band_shares(test["band"])}, index=BANDS),
        "no_history": float((test[f"{GROUP}_runs_{DAYS}d"] == 0).mean()),
    }


def main() -> None:
    """Prints the baseline's scores for arrivals and departures."""
    columns = ["day", "band", f"{GROUP}_runs_{DAYS}d", *band_share_columns(GROUP, DAYS)]
    conn = connect()
    for kind in KINDS:
        frame = conn.execute(f"SELECT {', '.join(columns)} FROM {kind}s").df()
        result = evaluate(frame)
        split = result["split"]
        print(f"=== {kind}s: train {split.train[0]} to {split.train[1]}, "
              f"valid {split.valid[0]} to {split.valid[1]}, test {split.test[0]} to {split.test[1]}")
        print(f"strength k = {result['strength']} (validation log loss: "
              + ", ".join(f"{k}: {v:.4f}" for k, v in result["losses"].items()) + ")")
        print(f"test stops whose train has no past runs: {result['no_history']:.1%}")
        print(pd.DataFrame({"overall shares": result["reference"], "baseline": result["baseline"]}).round(4))
        print("bands, test:\n", result["bands"].round(4))
        print("calibration of P(late), test:\n", result["calibration"].round(3))
        print()
    conn.close()


if __name__ == "__main__":
    main()
