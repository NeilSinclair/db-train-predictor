"""The first real model: gradient-boosted trees over the six bands (D28).

scikit-learn's ``HistGradientBoostingClassifier`` learns from every column
in ``features.FEATURES`` at once, including combinations (a route at a
given hour) that single-feature lookups can't see. Text columns are
categorical. Route and train have thousands of values, so they enter
through their history features rather than by name.

Trained on the training days, with early stopping on the validation days;
D22's calibration is then fitted on the validation days too, and the test
days are only scored (D29). Each fitted model is saved to
``data/model/trees_<kind>.joblib``.

The app uses a second fit (``final``, D32): the same settings trained on
every complete day but the last week, which stops the training and fits
the calibration. It has no test days, so it can't be scored; the scores
of the first fit stand for it. Saved to ``data/model/final_<kind>.joblib``.

Examples::

    $ uv run db-model-trees
    $ uv run db-model-final
"""

from dataclasses import dataclass, replace
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy.special import softmax
from sklearn.ensemble import HistGradientBoostingClassifier

from db_model import DATA_DIR, baseline
from db_model import calibration as calibration_module
from db_model.calibration import Calibration
from db_model.features import BANDS, FEATURES, KINDS
from db_model.load import connect
from db_model.metrics import (auc, band_calibration, band_indices, calibration, is_late, late_probability, log_loss,
                              summary)
from db_model.split import final_split, make_split

CATEGORICAL = ["eva", "category", "operator", "position"]
# Features grouped for the with/without comparison: each group is shuffled
# as a whole, so related columns can't stand in for each other.
FEATURE_GROUPS = {
    "train history": [c for c in FEATURES if c.startswith("train_")],
    "route history": [c for c in FEATURES if c.startswith("route_")],
    "station history": [c for c in FEATURES if c.startswith("station_") and c != "station_hour_trains"],
    "operator and category": ["operator", "category"],
    "station": ["eva"],
    "position on the trip": ["minutes_from_start", "stops_before", "stops_after", "trip_stops",
                             "position", "dwell"],
    "weekday and hour": ["weekday", "hour"],
    "trains that hour": ["station_hour_trains"],
    "coupled": ["coupled"],
}
# Chosen on the validation days (``tune``, 2026-12-09, model.md): large
# leaves, and a slower learning rate than the default 0.1.
PARAMS = {
    "learning_rate": 0.05,
    "max_iter": 1000,
    "max_leaf_nodes": 63,
    "min_samples_leaf": 3000,
    "l2_regularization": 0.0,
    "max_features": 1.0,
    "early_stopping": True,
    "n_iter_no_change": 20,
    "random_state": 0,
}


@dataclass(frozen=True)
class TreesModel:
    """A fitted classifier, the categories it knows, and its calibration."""

    classifier: HistGradientBoostingClassifier
    categories: dict[str, list[str]]
    calibration: Calibration | None = None

    def matrix(self, frame: pd.DataFrame) -> pd.DataFrame:
        """The classifier's input.

        Args:
            frame: Stops with the columns in ``FEATURES``.

        Returns:
            ``FEATURES`` with text columns as categoricals (values not seen
            in training become missing) and the rest as floats.
        """
        return matrix(frame, self.categories)

    def raw(self, frame: pd.DataFrame) -> np.ndarray:
        """Raw per-band scores, before softmax.

        Args:
            frame: Stops with the columns in ``FEATURES``.

        Returns:
            One row per stop, one column per band in ``BANDS`` order.
        """
        return self.classifier.decision_function(self.matrix(frame))

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        """Band probabilities, calibrated if a calibration is fitted.

        Args:
            frame: Stops with the columns in ``FEATURES``.

        Returns:
            One row per stop, one column per band in ``BANDS`` order.
        """
        raw = self.raw(frame)
        return self.calibration.apply(raw) if self.calibration else softmax(raw, axis=1)


def matrix(frame: pd.DataFrame, categories: dict[str, list[str]]) -> pd.DataFrame:
    """Builds the classifier's input from stops.

    Args:
        frame: Stops with the columns in ``FEATURES``.
        categories: The known values of each column in ``CATEGORICAL``.

    Returns:
        The input, with one column per feature.
    """
    x = pd.DataFrame(index=frame.index)
    for column in FEATURES:
        if column in CATEGORICAL:
            values = frame[column].astype("string")
            values = values.where(values.isin(categories[column]))
            x[column] = pd.Categorical(values, categories=categories[column])
        else:
            x[column] = pd.to_numeric(frame[column], errors="coerce").astype(float)
    return x


def fit(train: pd.DataFrame, valid: pd.DataFrame, params: dict = PARAMS) -> TreesModel:
    """Trains on ``train``, stops early and calibrates on ``valid``.

    Args:
        train: Training stops, with ``band`` and ``FEATURES``.
        valid: Validation stops, likewise.
        params: ``HistGradientBoostingClassifier`` settings.

    Returns:
        The calibrated model.

    Raises:
        ValueError: If a band never occurs in the training stops.
    """
    missing = set(BANDS) - set(train["band"])
    if missing:
        raise ValueError(f"No training stops in band(s) {sorted(missing)}")
    categories = {c: sorted(train[c].dropna().astype(str).unique()) for c in CATEGORICAL}
    classifier = HistGradientBoostingClassifier(**params, categorical_features="from_dtype")
    classifier.fit(matrix(train, categories), band_indices(train["band"]),
                   X_val=matrix(valid, categories), y_val=band_indices(valid["band"]))
    model = TreesModel(classifier, categories)
    return replace(model, calibration=calibration_module.fit(model.raw(valid), valid["band"]))


def group_importance(model: TreesModel, frame: pd.DataFrame, groups: dict[str, list[str]] = FEATURE_GROUPS,
                     sample: int = 50_000, seed: int = 0) -> pd.DataFrame:
    """How much worse the model gets when one group of features is shuffled.

    Shuffling a group's columns across stops (together, so they stay
    consistent with each other) keeps their values but breaks their link
    to the outcome, as if the model had to do without them.

    Args:
        model: A fitted model.
        frame: Stops to score on, e.g. the test days.
        groups: Feature groups, by name.
        sample: How many stops to use, for speed.
        seed: Random seed.

    Returns:
        One row per group, most important first: ``auc_drop`` and
        ``log_loss_rise`` (bits).
    """
    rng = np.random.default_rng(seed)
    frame = frame.sample(min(sample, len(frame)), random_state=seed)
    late = is_late(frame["band"])
    base = model.predict(frame)
    base_auc, base_loss = auc(late_probability(base), late), log_loss(base, frame["band"])
    rows = []
    for name, columns in groups.items():
        shuffled = frame.copy()
        order = rng.permutation(len(frame))
        shuffled[columns] = frame[columns].to_numpy()[order]
        probabilities = model.predict(shuffled)
        rows.append({"group": name,
                     "auc_drop": base_auc - auc(late_probability(probabilities), late),
                     "log_loss_rise": log_loss(probabilities, frame["band"]) - base_loss})
    return pd.DataFrame(rows).sort_values("auc_drop", ascending=False).reset_index(drop=True)


def by_group(probabilities: np.ndarray, frame: pd.DataFrame, column: str, min_stops: int = 2000) -> pd.DataFrame:
    """Predicted against observed P(late) per value of a column.

    Args:
        probabilities: One row per stop.
        frame: The same stops, with ``band`` and ``column``.
        column: What to group by, e.g. ``"category"``.
        min_stops: Leave out values with fewer stops.

    Returns:
        One row per value, largest first: ``stops``, ``predicted``,
        ``observed``.
    """
    table = pd.DataFrame({column: frame[column].to_numpy(), "predicted": late_probability(probabilities),
                          "observed": is_late(frame["band"])})
    table = table.groupby(column).agg(stops=("observed", "size"), predicted=("predicted", "mean"),
                                      observed=("observed", "mean"))
    return table[table["stops"] >= min_stops].sort_values("stops", ascending=False)


def evaluate(frame: pd.DataFrame, params: dict = PARAMS) -> dict:
    """Fits the trees and the baseline on one kind of stop and scores both.

    Args:
        frame: All stops of one kind, with ``day``, ``band`` and ``FEATURES``.
        params: ``HistGradientBoostingClassifier`` settings.

    Returns:
        ``split``, ``model``, ``iterations``, ``summaries`` (test scores of
        the overall shares, the baseline, and the trees before and after
        calibration), ``calibration`` (test, calibrated trees),
        ``band_calibration`` (the same per band), ``bands``,
        ``by_category`` and ``importance``.
    """
    split = make_split(frame["day"])
    part = split.part(frame["day"])
    train, valid, test = (frame[part == name] for name in ("train", "valid", "test"))
    prior = baseline.band_shares(train["band"])
    strength, _ = baseline.fit_strength(valid, prior)
    model = fit(train, valid, params)
    calibrated = model.predict(test)
    uncalibrated = softmax(model.raw(test), axis=1)
    return {
        "split": split,
        "model": model,
        "iterations": model.classifier.n_iter_,
        "summaries": pd.DataFrame({
            "overall shares": summary(np.tile(prior, (len(test), 1)), test["band"], prior),
            "baseline": summary(baseline.predict(test, prior, strength), test["band"], prior),
            "trees": summary(uncalibrated, test["band"], prior),
            "trees, calibrated": summary(calibrated, test["band"], prior),
        }),
        "calibration": calibration(calibrated, test["band"]),
        "band_calibration": band_calibration(calibrated, test["band"]),
        "bands": pd.DataFrame({"predicted": calibrated.mean(axis=0),
                               "observed": baseline.band_shares(test["band"])}, index=BANDS),
        "by_category": by_group(calibrated, test, "category"),
        "importance": group_importance(model, test),
    }


def final_path(kind: str) -> Path:
    """Where the app's model for one kind is saved.

    Args:
        kind: ``"arrival"`` or ``"departure"``.

    Returns:
        ``data/model/final_<kind>.joblib``.
    """
    return DATA_DIR / f"final_{kind}.joblib"


def fit_final(frame: pd.DataFrame, params: dict = PARAMS) -> dict:
    """Fits the app's model on every complete day (D32).

    Args:
        frame: All stops of one kind, with ``day``, ``band`` and ``FEATURES``.
        params: ``HistGradientBoostingClassifier`` settings.

    Returns:
        ``model``, ``train`` and ``valid`` (first and last day of each),
        and ``valid_bands``: mean predicted against observed share per band
        on the validation days. Those days fitted the calibration, so this
        checks the fit, not how good the model is.
    """
    train_days, valid_days = final_split(frame["day"])
    days = pd.to_datetime(frame["day"]).dt.date
    train = frame[(days >= train_days[0]) & (days <= train_days[1])]
    valid = frame[(days >= valid_days[0]) & (days <= valid_days[1])]
    model = fit(train, valid, params)
    return {
        "model": model,
        "train": train_days,
        "valid": valid_days,
        "valid_bands": pd.DataFrame({"predicted": model.predict(valid).mean(axis=0),
                                     "observed": baseline.band_shares(valid["band"])}, index=BANDS),
    }


def main_final() -> None:
    """Fits and saves the app's model for arrivals and for departures."""
    conn = connect()
    for kind in KINDS:
        frame = conn.execute(f"SELECT * FROM {kind}s").df()
        result = fit_final(frame)
        model = result["model"]
        print(f"=== {kind}s: train {result['train'][0]} to {result['train'][1]}, "
              f"valid {result['valid'][0]} to {result['valid'][1]}")
        print(f"trees: {model.classifier.n_iter_} iterations; calibration T = {model.calibration.temperature:.3f}, "
              f"biases {np.round(model.calibration.biases, 3).tolist()}")
        print("bands, validation days (fitted the calibration):\n", result["valid_bands"].round(4))
        joblib.dump(model, final_path(kind))
        print(f"saved {final_path(kind)}\n")
    conn.close()


def main() -> None:
    """Trains, scores and saves a model for arrivals and for departures."""
    conn = connect()
    pd.set_option("display.width", 160)
    for kind in KINDS:
        frame = conn.execute(f"SELECT * FROM {kind}s").df()
        result = evaluate(frame)
        split, model = result["split"], result["model"]
        print(f"=== {kind}s: train {split.train[0]} to {split.train[1]}, "
              f"valid {split.valid[0]} to {split.valid[1]}, test {split.test[0]} to {split.test[1]}")
        print(f"trees: {result['iterations']} iterations; calibration T = {model.calibration.temperature:.3f}, "
              f"biases {np.round(model.calibration.biases, 3).tolist()}")
        print(result["summaries"].round(4).to_string())
        print("bands, test:\n", result["bands"].round(4))
        print("calibration of P(late), test:\n", result["calibration"].round(3))
        print("calibration per band, test:\n", result["band_calibration"].round(4))
        print("P(late) by category, test:\n", result["by_category"].round(3))
        print("shuffling each feature group, test sample:\n", result["importance"].round(4))
        path = DATA_DIR / f"trees_{kind}.joblib"
        joblib.dump(model, path)
        print(f"saved {path}\n")
    conn.close()


if __name__ == "__main__":
    main()
