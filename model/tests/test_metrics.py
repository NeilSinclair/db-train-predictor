"""Tests for the scores."""

import numpy as np
import pandas as pd
import pytest

from db_model import metrics
from db_model.features import BANDS


def one_hot(bands: list[str]) -> np.ndarray:
    """Probability 1 on each stop's own band.

    Args:
        bands: Band names.

    Returns:
        One row per stop, one column per band.
    """
    return np.eye(len(BANDS))[metrics.band_indices(pd.Series(bands))]


def test_log_loss_is_zero_when_certain_and_right():
    bands = pd.Series(["on time", "60+"])
    assert metrics.log_loss(one_hot(list(bands)), bands) == 0


def test_log_loss_of_even_odds_is_log2_of_the_band_count():
    bands = pd.Series(["on time", "cancelled", "15-30"])
    even = np.full((3, len(BANDS)), 1 / len(BANDS))
    assert metrics.log_loss(even, bands) == pytest.approx(np.log2(6))


def test_log_loss_of_certain_and_wrong_is_large_but_finite():
    loss = metrics.log_loss(one_hot(["60+"]), pd.Series(["on time"]))
    assert 30 < loss < 50


def test_unknown_bands_are_refused():
    with pytest.raises(ValueError):
        metrics.band_indices(pd.Series(["late-ish"]))


def test_auc_perfect_reversed_and_tied():
    positive = np.array([True, True, False, False])
    assert metrics.auc(np.array([0.9, 0.8, 0.2, 0.1]), positive) == 1
    assert metrics.auc(np.array([0.1, 0.2, 0.8, 0.9]), positive) == 0
    assert metrics.auc(np.full(4, 0.5), positive) == 0.5


def test_auc_counts_pairs():
    # Late scores 0.6 and 0.3; on-time 0.4 and 0.1: 3 of 4 pairs right.
    assert metrics.auc(np.array([0.6, 0.3, 0.4, 0.1]), np.array([True, True, False, False])) == 0.75


def test_auc_needs_both_classes():
    with pytest.raises(ValueError):
        metrics.auc(np.array([0.5]), np.array([True]))


def test_summary_of_the_reference_removes_no_uncertainty():
    bands = pd.Series(["on time"] * 6 + ["6-15", "cancelled"] * 2)
    reference = np.array([0.6, 0.2, 0, 0, 0, 0.2])
    result = metrics.summary(np.tile(reference, (len(bands), 1)), bands, reference)
    assert result["uncertainty_removed"] == pytest.approx(0)
    assert result["auc_late"] == 0.5
    assert result["brier_late"] == pytest.approx(0.6 * 0.4 ** 2 + 0.4 * 0.6 ** 2)


def test_calibration_compares_predicted_and_observed_per_group():
    probabilities = np.zeros((4, len(BANDS)))
    probabilities[:, 0] = [0.9, 0.9, 0.2, 0.2]  # P(late) 0.1, 0.1, 0.8, 0.8
    probabilities[:, 1] = 1 - probabilities[:, 0]
    bands = pd.Series(["on time", "on time", "6-15", "on time"])
    table = metrics.calibration(probabilities, bands, groups=2)
    assert table["stops"].tolist() == [2, 2]
    assert table["predicted"].tolist() == pytest.approx([0.1, 0.8])
    assert table["observed"].tolist() == [0, 0.5]


def test_event_calibration_sorts_by_predicted_chance():
    table = metrics.event_calibration(np.array([0.9, 0.1, 0.8, 0.2]), np.array([True, False, False, False]),
                                      groups=2)
    assert table["predicted"].tolist() == pytest.approx([0.15, 0.85])
    assert table["observed"].tolist() == [0, 0.5]


def test_band_calibration_of_a_perfect_model_has_no_error():
    bands = pd.Series(["on time", "6-15", "cancelled", "on time"])
    table = metrics.band_calibration(one_hot(list(bands)), bands, groups=2)
    assert list(table.index) == BANDS
    assert table["error"].tolist() == pytest.approx([0] * len(BANDS))
    assert table.loc["on time", ["predicted", "observed"]].tolist() == [0.5, 0.5]


def test_band_calibration_finds_a_band_predicted_too_often():
    probabilities = np.zeros((4, len(BANDS)))
    probabilities[:, BANDS.index("on time")] = 0.5
    probabilities[:, BANDS.index("6-15")] = 0.5
    bands = pd.Series(["on time"] * 4)
    table = metrics.band_calibration(probabilities, bands, groups=2)
    assert table.loc["6-15", "error"] == pytest.approx(0.5)
    assert table.loc["6-15", ["top_predicted", "top_observed"]].tolist() == [0.5, 0]
    assert table.loc["on time", "error"] == pytest.approx(0.5)
