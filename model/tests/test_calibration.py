"""Tests for D22's temperature-and-bias calibration."""

import numpy as np
import pandas as pd
import pytest
from scipy.special import softmax

from db_model import calibration
from db_model.features import BANDS


def sample_bands(probabilities: np.ndarray, seed: int = 0) -> pd.Series:
    """Draws one band per row from its probabilities.

    Args:
        probabilities: One row per stop.
        seed: Random seed.

    Returns:
        Band names.
    """
    rng = np.random.default_rng(seed)
    cumulative = probabilities.cumsum(axis=1)
    draws = (rng.random(len(probabilities))[:, None] > cumulative).sum(axis=1)
    return pd.Series([BANDS[i] for i in np.minimum(draws, len(BANDS) - 1)])


def test_already_calibrated_scores_are_left_almost_alone():
    raw = np.random.default_rng(1).normal(size=(40_000, 6))
    fitted = calibration.fit(raw, sample_bands(softmax(raw, axis=1)))
    assert fitted.temperature == pytest.approx(1, abs=0.05)
    assert fitted.biases == pytest.approx(np.zeros(6), abs=0.06)


def test_overconfident_scores_with_a_shifted_base_rate_are_corrected():
    raw = np.random.default_rng(2).normal(size=(40_000, 6)) * 3
    true_biases = np.array([0, 0.5, -0.5, 0, 1.0, 0])
    bands = sample_bands(softmax(raw / 3 + true_biases, axis=1))
    fitted = calibration.fit(raw, bands)
    assert fitted.temperature == pytest.approx(3, rel=0.08)
    assert fitted.biases == pytest.approx(true_biases, abs=0.08)


def test_apply_gives_probabilities():
    fitted = calibration.Calibration(temperature=2.0, biases=np.array([0, 1, 0, 0, 0, -1.0]))
    probabilities = fitted.apply(np.random.default_rng(3).normal(size=(5, 6)))
    assert probabilities.sum(axis=1) == pytest.approx(np.ones(5))
    assert (probabilities > 0).all()
