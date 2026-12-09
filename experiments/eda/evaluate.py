"""Measures how much each feature on its own tells us about the delay band.

For each feature, the band shares per value (numbers: per decile) are
learnt on the earlier weeks and scored on the later weeks, split by time
as D22 requires. The score is the drop in log loss compared with
predicting the overall band shares for every stop: 0% means the feature
says nothing, and the more it drops the more it says. Run ``features.py``
first.

Example::

    $ uv run --group eda python experiments/eda/evaluate.py
"""

import numpy as np
import pandas as pd

from features import BANDS
from load import connect

TRAIN_UNTIL = "2026-11-24"
# Band shares of a feature value are pulled towards the overall shares as if
# that many average stops had been seen too, so rare values don't overfit.
SMOOTHING = 50
DECILES = 10

CATEGORICAL = [
    "category", "operator", "eva", "state", "train", "route", "weekday", "hour",
    "coupled", "construction", "cancelled_day_ahead", "position",
]
NUMERIC = [
    "minutes_from_start", "stops_before", "stops_after", "trip_stops", "dwell", "station_hour_trains",
    *[f"{g}_{s}_{d}d" for g in ("train", "route", "station", "state", "network")
      for s in ("late", "delay", "cancel") for d in (7, 28)],
    "network_late_1d", "train_runs_28d",
]


def log_loss(probabilities: np.ndarray, bands: pd.Series) -> float:
    """Mean negative log likelihood of the true bands.

    Args:
        probabilities: One row per stop, one column per band in ``BANDS`` order.
        bands: The true band of each stop.

    Returns:
        The log loss.
    """
    index = bands.map({b: i for i, b in enumerate(BANDS)}).to_numpy()
    return float(-np.mean(np.log(np.clip(probabilities[np.arange(len(index)), index], 1e-9, 1))))


def bucket(train: pd.Series, test: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Turns a numeric feature into deciles learnt on the training weeks.

    Args:
        train: The feature on the training weeks.
        test: The feature on the test weeks.

    Returns:
        Bucket labels for both; missing values get their own bucket.
    """
    edges = np.unique(np.nanquantile(train.astype(float), np.linspace(0, 1, DECILES + 1)))
    edges[0], edges[-1] = -np.inf, np.inf

    def cut(values: pd.Series) -> pd.Series:
        """Labels each value with its decile, or "missing".

        Args:
            values: Feature values.

        Returns:
            The labels.
        """
        return pd.cut(values.astype(float), edges, duplicates="drop").astype(str).where(values.notna(), "missing")

    return cut(train), cut(test)


def score(train: pd.DataFrame, test: pd.DataFrame, feature: str, base: pd.Series) -> dict:
    """Scores one feature.

    Args:
        train: Training rows with the feature column and ``band``.
        test: Test rows likewise.
        feature: The column to score.
        base: Overall band shares on the training weeks.

    Returns:
        The feature's name, coverage, log loss drop and the spread of the
        share 6+ late or cancelled across its values.
    """
    if feature in NUMERIC:
        x_train, x_test = bucket(train[feature], test[feature])
    else:
        x_train, x_test = train[feature].astype(str), test[feature].astype(str)
    counts = pd.crosstab(x_train, train["band"]).reindex(columns=BANDS, fill_value=0)
    shares = (counts + SMOOTHING * base) .div(counts.sum(axis=1) + SMOOTHING, axis=0)
    probabilities = shares.reindex(x_test).fillna(base).to_numpy()
    base_loss = log_loss(np.tile(base.to_numpy(), (len(test), 1)), test["band"])
    late_share = 1 - shares["on time"]
    sizes = counts.sum(axis=1)
    big = late_share[sizes >= 500]
    return {
        "feature": feature,
        "coverage": round(train[feature].notna().mean() * 100, 1),
        "log loss drop %": round((1 - log_loss(probabilities, test["band"]) / base_loss) * 100, 2),
        "late share: lowest": round(big.min() * 100, 1) if len(big) else None,
        "highest": round(big.max() * 100, 1) if len(big) else None,
    }


def evaluate(kind: str) -> pd.DataFrame:
    """Scores every feature for arrivals or departures.

    Args:
        kind: ``"arrival"`` or ``"departure"``.

    Returns:
        One row per feature, most informative first.
    """
    conn = connect()
    events = conn.execute(f"SELECT * FROM {kind}s").df()
    conn.close()
    train = events[events["day"] <= pd.Timestamp(TRAIN_UNTIL)]
    test = events[events["day"] > pd.Timestamp(TRAIN_UNTIL)]
    base = train["band"].value_counts(normalize=True).reindex(BANDS, fill_value=0)
    rows = [score(train, test, f, base) for f in CATEGORICAL + NUMERIC]
    return pd.DataFrame(rows).sort_values("log loss drop %", ascending=False)


def main() -> None:
    """Prints the feature scores for arrivals and departures."""
    pd.set_option("display.width", 200)
    for kind in ("arrival", "departure"):
        print(f"--- {kind}s")
        print(evaluate(kind).to_string(index=False))
        print()


if __name__ == "__main__":
    main()
