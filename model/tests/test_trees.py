"""Tests for the gradient-boosted trees model, on made-up stops."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from db_model import trees
from db_model.features import BANDS, FEATURES
from db_model.metrics import auc, is_late, late_probability

SMALL = {**trees.PARAMS, "max_iter": 60, "min_samples_leaf": 20, "max_leaf_nodes": 15}


def made_up(n: int, seed: int, first: date = date(2026, 10, 21), days: int = 49) -> pd.DataFrame:
    """Stops where only the train's past late share and the operator matter.

    Trains with a high ``train_late_28d`` and operator "bad" are late more
    often; every other feature is noise.

    Args:
        n: How many stops.
        seed: Random seed.
        first: The first day.
        days: Spread over this many days.

    Returns:
        Stops with ``day``, ``band`` and every column in ``FEATURES``.
    """
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame({c: rng.random(n) for c in FEATURES})
    frame["eva"] = rng.choice([8000105, 8011160, 8000261], n)
    frame["category"] = rng.choice(["ICE", "RE", "RB"], n)
    frame["operator"] = rng.choice(["good", "bad"], n)
    frame["position"] = rng.choice(["first", "between", "last"], n)
    frame["day"] = [first + timedelta(days=int(d)) for d in rng.integers(0, days, n)]
    risk = 0.1 + 0.6 * frame["train_late_28d"] + 0.2 * (frame["operator"] == "bad")
    late = rng.random(n) < risk
    severity = rng.choice(np.arange(1, 6), n, p=[0.45, 0.25, 0.15, 0.05, 0.10])
    frame["band"] = [BANDS[s] if is_late else "on time" for s, is_late in zip(severity, late)]
    return frame


@pytest.fixture(scope="module")
def fitted() -> tuple[trees.TreesModel, pd.DataFrame]:
    """A small model trained on made-up stops, and fresh stops to test on."""
    model = trees.fit(made_up(6000, 0), made_up(2000, 1), SMALL)
    return model, made_up(3000, 2)


def test_feature_groups_cover_every_feature_once():
    grouped = [c for columns in trees.FEATURE_GROUPS.values() for c in columns]
    assert sorted(grouped) == sorted(FEATURES)


def test_matrix_keeps_training_categories_and_drops_unseen_ones():
    frame = made_up(5, 0)
    frame.loc[0, "operator"] = "never seen"
    frame.loc[1, "operator"] = None
    x = trees.matrix(frame, {"eva": ["8000105"], "category": ["ICE"], "operator": ["bad", "good"],
                             "position": ["between"]})
    assert list(x.columns) == FEATURES
    assert list(x["operator"].cat.categories) == ["bad", "good"]
    assert x["operator"].isna()[:2].all()
    assert x["minutes_from_start"].dtype == float


def test_predictions_are_probabilities_in_band_order(fitted):
    model, test = fitted
    probabilities = model.predict(test)
    assert probabilities.shape == (len(test), len(BANDS))
    assert probabilities.sum(axis=1) == pytest.approx(np.ones(len(test)))
    observed = test["band"].value_counts(normalize=True).reindex(BANDS).to_numpy()
    assert probabilities.mean(axis=0) == pytest.approx(observed, abs=0.03)


def test_the_model_learns_the_signal(fitted):
    model, test = fitted
    assert auc(late_probability(model.predict(test)), is_late(test["band"])) > 0.7


def test_shuffling_the_informative_group_hurts_most(fitted):
    model, test = fitted
    table = trees.group_importance(model, test, sample=3000)
    assert table.loc[0, "group"] == "train history"
    noise = table.set_index("group").loc["weekday and hour", "auc_drop"]
    assert abs(noise) < 0.02


def test_training_needs_every_band():
    train = made_up(500, 0)
    train = train[train["band"] != "60+"]
    with pytest.raises(ValueError, match="60\\+"):
        trees.fit(train, made_up(200, 1), SMALL)


def test_by_group_compares_predicted_and_observed(fitted):
    model, test = fitted
    table = trees.by_group(model.predict(test), test, "operator", min_stops=10)
    assert set(table.index) == {"good", "bad"}
    assert table.loc["bad", "observed"] > table.loc["good", "observed"]
    assert table["stops"].sum() == len(test)


def test_evaluate_scores_everything_on_the_test_days():
    result = trees.evaluate(made_up(12_000, 3), SMALL)
    summaries = result["summaries"]
    assert list(summaries.columns) == ["overall shares", "baseline", "trees", "trees, calibrated"]
    assert summaries.loc["stops", "trees"] == summaries.loc["stops", "baseline"]
    assert summaries.loc["auc_late", "trees, calibrated"] > 0.7
    assert len(result["importance"]) == len(trees.FEATURE_GROUPS)

    assert list(result["band_calibration"].index) == BANDS

def test_fit_final_validates_on_the_last_week_and_is_calibrated():
    result = trees.fit_final(made_up(12_000, 4), SMALL)
    assert result["valid"] == (date(2026, 12, 2), date(2026, 12, 8))
    assert result["train"] == (date(2026, 10, 21), date(2026, 12, 1))
    assert result["model"].calibration is not None
    bands = result["valid_bands"]
    assert bands["predicted"].to_numpy() == pytest.approx(bands["observed"].to_numpy(), abs=0.03)


def test_final_models_are_saved_apart_from_the_scored_ones():
    assert trees.final_path("arrival").name == "final_arrival.joblib"
