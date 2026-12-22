"""Predicting the delay in minutes, and comparing that with the bands.

The trees (D30) predict a probability for each delay band. This module
tries the other way: regression trees that predict the delay itself, a
number of minutes, from the same features and on the same split (D29).

Two regressions are fitted, because the best single number depends on
how errors are counted:

- **Squared error** learns the average delay; it is scored by RMSE.
- **Absolute error** learns the median delay; it is scored by MAE.

They are compared with simple statistics and with numbers read off the
band probabilities: the average (each band's chance times the average
delay inside that band) and the median (the delay where the chances,
added up in order, pass one half; inside the band, the spread of past
delays in that band is used).

Cancelled stops have no delay and are left out. Delays are clipped to
0-180 minutes: early counts as on time, and the few recorded delays
beyond three hours (under 0.1% of stops) are mostly glitches.

Example::

    $ uv run db-model-regression
"""

from dataclasses import dataclass

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from db_model import DATA_DIR
from db_model.features import BANDS, KINDS
from db_model.load import connect
from db_model.split import make_split
from db_model.trees import CATEGORICAL, PARAMS, TreesModel, matrix

CLIP = (0.0, 180.0)
# The bands that have a delay, in order; cancelled is last in BANDS.
DELAY_BANDS = BANDS[:-1]
# Points of each band's quantile function that are kept: 0%, 1%, ..., 100%.
GRID = np.linspace(0, 1, 101)


def clipped(delay: pd.Series) -> np.ndarray:
    """Delays in minutes, clipped to ``CLIP``.

    Args:
        delay: Delays in minutes.

    Returns:
        The clipped delays as floats.
    """
    return np.clip(pd.to_numeric(delay).to_numpy(dtype=float), *CLIP)


def with_delay(frame: pd.DataFrame) -> pd.DataFrame:
    """The stops that weren't cancelled and have a delay.

    Args:
        frame: Stops with ``band`` and ``delay``.

    Returns:
        Those stops.
    """
    return frame[(frame["band"] != "cancelled") & frame["delay"].notna()]


@dataclass(frozen=True)
class BandMinutes:
    """How delays spread inside each band, learnt from past stops.

    Attributes:
        means: The average delay in each of ``DELAY_BANDS``.
        quantiles: One row per band in ``DELAY_BANDS``: the delay at each
            point of ``GRID`` (row ``i``, column ``j`` is the ``GRID[j]``
            quantile of the delays in band ``i``).
    """

    means: np.ndarray
    quantiles: np.ndarray


def band_minutes(frame: pd.DataFrame) -> BandMinutes:
    """Learns how delays spread inside each band.

    Args:
        frame: Stops with ``band`` and ``delay``; cancelled ones are ignored.

    Returns:
        The spread of each band's delays.

    Raises:
        ValueError: If a band has no stops.
    """
    frame = with_delay(frame)
    delays = clipped(frame["delay"])
    means, quantiles = [], []
    for band in DELAY_BANDS:
        inside = delays[(frame["band"] == band).to_numpy()]
        if len(inside) == 0:
            raise ValueError(f"No stops in band {band}")
        means.append(inside.mean())
        quantiles.append(np.quantile(inside, GRID))
    return BandMinutes(np.array(means), np.array(quantiles))


def _delay_shares(probabilities: np.ndarray) -> np.ndarray:
    """The delay bands' probabilities, given the stop isn't cancelled.

    Args:
        probabilities: One row per stop, one column per band in ``BANDS``.

    Returns:
        One row per stop, one column per band in ``DELAY_BANDS``, rows
        summing to one.
    """
    shares = probabilities[:, :len(DELAY_BANDS)]
    return shares / shares.sum(axis=1, keepdims=True)


def expected_delay(probabilities: np.ndarray, minutes: BandMinutes) -> np.ndarray:
    """The average delay the band probabilities imply.

    Each band's chance (given the stop isn't cancelled) times the average
    delay inside that band, summed.

    Args:
        probabilities: One row per stop, one column per band in ``BANDS``.
        minutes: How delays spread inside each band.

    Returns:
        One delay in minutes per stop.
    """
    return _delay_shares(probabilities) @ minutes.means


def delay_quantile(probabilities: np.ndarray, minutes: BandMinutes, q: float) -> np.ndarray:
    """The delay the stop stays under with chance ``q``, from the bands.

    The bands' chances are added up in order until they reach ``q``; the
    band where that happens holds the answer, and the spread of past
    delays inside that band says where in it. For example, with on time
    40% and 6-15 60%, the median is a sixth of the way through 6-15's
    past delays.

    Args:
        probabilities: One row per stop, one column per band in ``BANDS``.
        minutes: How delays spread inside each band.
        q: The quantile, between 0 and 1 (0.5 for the median).

    Returns:
        One delay in minutes per stop.
    """
    shares = _delay_shares(probabilities)
    total = np.cumsum(shares, axis=1)
    rows = np.arange(len(shares))
    band = np.minimum(np.argmax(total >= q - 1e-9, axis=1), len(DELAY_BANDS) - 1)
    inside = shares[rows, band]
    before = total[rows, band] - inside
    fraction = np.clip(np.divide(q - before, inside, out=np.zeros_like(inside), where=inside > 0), 0, 1)
    position = fraction * (len(GRID) - 1)
    low = np.floor(position).astype(int)
    high = np.minimum(low + 1, len(GRID) - 1)
    weight = position - low
    return minutes.quantiles[band, low] * (1 - weight) + minutes.quantiles[band, high] * weight


@dataclass(frozen=True)
class DelayModel:
    """A fitted regression and the categories it knows."""

    regressor: HistGradientBoostingRegressor
    categories: dict[str, list[str]]

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        """Predicted delays.

        Args:
            frame: Stops with the columns in ``FEATURES``.

        Returns:
            One delay in minutes per stop.
        """
        return self.regressor.predict(matrix(frame, self.categories))


def fit(train: pd.DataFrame, valid: pd.DataFrame, loss: str, params: dict = PARAMS) -> DelayModel:
    """Trains a regression on ``train``, stopping early on ``valid``.

    Args:
        train: Training stops, with ``band``, ``delay`` and ``FEATURES``;
            cancelled ones are left out.
        valid: Validation stops, likewise.
        loss: ``"squared_error"`` (learns the average) or
            ``"absolute_error"`` (learns the median).
        params: ``HistGradientBoostingRegressor`` settings.

    Returns:
        The fitted model.
    """
    train, valid = with_delay(train), with_delay(valid)
    categories = {c: sorted(train[c].dropna().astype(str).unique()) for c in CATEGORICAL}
    regressor = HistGradientBoostingRegressor(**params, loss=loss, categorical_features="from_dtype")
    regressor.fit(matrix(train, categories), clipped(train["delay"]),
                  X_val=matrix(valid, categories), y_val=clipped(valid["delay"]))
    return DelayModel(regressor, categories)


def scores(predicted: np.ndarray, actual: np.ndarray) -> dict:
    """How close predicted delays come to what happened.

    Args:
        predicted: Predicted delays in minutes.
        actual: Actual delays in minutes.

    Returns:
        ``mae`` (mean absolute error, minutes), ``rmse`` (root mean
        squared error, minutes), ``r2`` (share of the variance explained;
        0 is no better than predicting the average for everyone) and
        ``within_5`` (share of stops predicted to within 5 minutes).
    """
    error = np.asarray(predicted, dtype=float) - np.asarray(actual, dtype=float)
    return {
        "mae": float(np.mean(np.abs(error))),
        "rmse": float(np.sqrt(np.mean(error ** 2))),
        "r2": float(1 - np.sum(error ** 2) / np.sum((actual - np.mean(actual)) ** 2)),
        "within_5": float(np.mean(np.abs(error) <= 5)),
    }


def evaluate(frame: pd.DataFrame, classifier: TreesModel, params: dict = PARAMS) -> dict:
    """Fits the regressions and scores every way of predicting minutes.

    Args:
        frame: All stops of one kind, with ``day``, ``band``, ``delay`` and
            ``FEATURES``.
        classifier: The band trees, trained on the same split (D29).
        params: ``HistGradientBoostingRegressor`` settings.

    Returns:
        ``split``; ``iterations`` of each regression; ``scores``, one row
        per method on the test stops that weren't cancelled; ``by_band``,
        the average actual and predicted delay per actual band; and
        ``middle_half``, how often the actual delay fell between the
        bands' 25% and 75% quantiles (50% if they are right), and how wide
        that range is on average.
    """
    split = make_split(frame["day"])
    part = split.part(frame["day"])
    train, valid, test = (with_delay(frame[part == name]) for name in ("train", "valid", "test"))
    actual = clipped(test["delay"])
    train_delays = clipped(train["delay"])
    minutes = band_minutes(train)
    probabilities = classifier.predict(test)
    squared = fit(train, valid, "squared_error", params)
    absolute = fit(train, valid, "absolute_error", params)
    history = pd.to_numeric(test["train_delay_28d"]).fillna(train_delays.mean()).to_numpy(dtype=float)
    predictions = {
        "overall median": np.full(len(test), np.median(train_delays)),
        "overall average": np.full(len(test), train_delays.mean()),
        "train's 28-day average": history,
        "bands → average": expected_delay(probabilities, minutes),
        "bands → median": delay_quantile(probabilities, minutes, 0.5),
        "regression, squared error": squared.predict(test),
        "regression, absolute error": absolute.predict(test),
    }
    by_band = pd.DataFrame({"actual": actual, **predictions}).groupby(test["band"].to_numpy()).mean()
    low, high = delay_quantile(probabilities, minutes, 0.25), delay_quantile(probabilities, minutes, 0.75)
    return {
        "split": split,
        "iterations": {"squared error": squared.regressor.n_iter_, "absolute error": absolute.regressor.n_iter_},
        "scores": pd.DataFrame({name: scores(p, actual) for name, p in predictions.items()}).T,
        "by_band": by_band.reindex([b for b in DELAY_BANDS if b in by_band.index]),
        "middle_half": {"inside": float(np.mean((actual >= low) & (actual <= high))),
                        "width": float(np.mean(high - low))},
    }


def main() -> None:
    """Scores the regressions against the bands, for arrivals and departures."""
    conn = connect(read_only=True)
    pd.set_option("display.width", 160)
    for kind in KINDS:
        frame = conn.execute(f"SELECT * FROM {kind}s").df()
        classifier = joblib.load(DATA_DIR / f"trees_{kind}.joblib")
        result = evaluate(frame, classifier)
        split = result["split"]
        print(f"=== {kind}s: train {split.train[0]} to {split.train[1]}, "
              f"valid {split.valid[0]} to {split.valid[1]}, test {split.test[0]} to {split.test[1]}")
        print("iterations:", result["iterations"])
        print("test stops, not cancelled; delays in minutes:\n", result["scores"].round(3).to_string())
        print("average delay per actual band:\n", result["by_band"].round(1).to_string())
        middle = result["middle_half"]
        print(f"bands' middle half (25%-75%): actual inside {middle['inside']:.1%}, "
              f"{middle['width']:.1f} min wide on average\n")
    conn.close()


if __name__ == "__main__":
    main()
