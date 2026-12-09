"""Tests for the train's-own-record baseline."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from db_model import baseline
from db_model.features import BANDS, band_share_columns

SHARES = band_share_columns("train", 28)
PRIOR = np.array([0.6, 0.2, 0.1, 0.05, 0.02, 0.03])


def stops(runs: list[float], shares: list[list[float]], bands: list[str] | None = None) -> pd.DataFrame:
    """Stops with the baseline's input columns.

    Args:
        runs: Past runs per stop.
        shares: Past band shares per stop, in ``BANDS`` order.
        bands: What happened, if needed.

    Returns:
        The frame.
    """
    frame = pd.DataFrame(shares, columns=SHARES)
    frame["train_runs_28d"] = runs
    if bands is not None:
        frame["band"] = bands
    return frame


def test_a_train_without_history_gets_the_overall_shares():
    frame = stops([0], [[np.nan] * 6])
    assert baseline.predict(frame, PRIOR, 5) == pytest.approx(PRIOR[None, :])


def test_history_and_prior_are_weighted_by_runs_and_strength():
    own = [0, 1, 0, 0, 0, 0]  # always 6-15 late
    probabilities = baseline.predict(stops([15], [own]), PRIOR, 5)
    assert probabilities[0] == pytest.approx((15 * np.array(own) + 5 * PRIOR) / 20)
    assert probabilities.sum() == pytest.approx(1)


def test_a_reliable_record_gets_little_smoothing_and_a_noisy_one_a_lot():
    rng = np.random.default_rng(0)
    n = 2000
    always = np.eye(6)[rng.integers(0, 6, n)]
    bands = [BANDS[i] for i in always.argmax(axis=1)]
    # Each train's record says exactly what will happen.
    strength, _ = baseline.fit_strength(stops([20] * n, always.tolist(), bands), PRIOR)
    assert strength == min(baseline.STRENGTHS)
    # The record is unrelated to what happens; outcomes follow the prior.
    outcomes = [BANDS[i] for i in rng.choice(6, n, p=PRIOR)]
    strength, _ = baseline.fit_strength(stops([3] * n, always.tolist(), outcomes), PRIOR)
    assert strength == max(baseline.STRENGTHS)


def test_evaluate_fits_on_validation_and_scores_the_test_days():
    first = date(2026, 10, 21)
    rows = []
    for day in range(49):
        for train in range(40):
            late = train % 2  # odd trains are always 6-15 late
            rows.append({"day": first + timedelta(days=day), "band": BANDS[late],
                         "train_runs_28d": min(day, 28),
                         **dict(zip(SHARES, np.eye(6)[late] if day else [np.nan] * 6))})
    result = baseline.evaluate(pd.DataFrame(rows))
    assert result["split"].test == (date(2026, 11, 25), date(2026, 12, 8))
    assert result["baseline"]["stops"] == 14 * 40
    assert result["baseline"]["auc_late"] == 1
    assert result["reference"]["auc_late"] == 0.5
    assert result["baseline"]["log_loss"] < result["reference"]["log_loss"]
    assert result["no_history"] == 0
