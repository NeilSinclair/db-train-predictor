"""Tests for predicting delays in minutes, on made-up stops."""

import numpy as np
import pandas as pd
import pytest

from db_model import regression, trees
from db_model.features import BANDS
from db_model.load import connect
from test_trees import SMALL, made_up

# A delay range per band, for made-up stops.
RANGES = {"on time": (0, 5), "6-15": (6, 14), "15-30": (15, 29), "30-60": (30, 59), "60+": (60, 150)}


def with_delays(frame: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Gives made-up stops a delay inside their band; none if cancelled.

    Args:
        frame: Stops with ``band``.
        seed: Random seed.

    Returns:
        The stops with ``delay``.
    """
    rng = np.random.default_rng(seed)
    frame = frame.copy()
    frame["delay"] = [None if band == "cancelled" else float(rng.integers(*RANGES[band], endpoint=True))
                      for band in frame["band"]]
    return frame


def one_band_each() -> pd.DataFrame:
    """Five stops per delay band, with delays spread evenly inside it."""
    rows = [{"band": band, "delay": low + (high - low) * i / 4}
            for band, (low, high) in RANGES.items() for i in range(5)]
    return pd.DataFrame(rows + [{"band": "cancelled", "delay": 999.0}])


def shares(*values: float) -> np.ndarray:
    """One stop's band probabilities, in ``BANDS`` order.

    Args:
        *values: One probability per band.

    Returns:
        A one-row array.
    """
    return np.array([values])


def test_clipped_counts_early_as_zero_and_caps_long_delays():
    assert regression.clipped(pd.Series([-3, 10, 500])).tolist() == [0, 10, 180]


def test_band_minutes_learns_each_bands_average_and_spread():
    minutes = regression.band_minutes(one_band_each())
    assert minutes.means.tolist() == pytest.approx([2.5, 10, 22, 44.5, 105])
    assert minutes.quantiles[1, 0] == 6 and minutes.quantiles[1, -1] == 14
    assert minutes.quantiles[1, 50] == 10


def test_band_minutes_needs_every_band():
    with pytest.raises(ValueError, match="60\\+"):
        regression.band_minutes(one_band_each().query("band != '60+'"))


def test_expected_delay_leaves_out_cancelled():
    minutes = regression.band_minutes(one_band_each())
    probabilities = shares(0.25, 0.25, 0, 0, 0, 0.5)
    assert regression.expected_delay(probabilities, minutes) == pytest.approx([(2.5 + 10) / 2])


def test_delay_quantile_finds_the_band_and_the_place_inside_it():
    minutes = regression.band_minutes(one_band_each())
    probabilities = shares(0.4, 0.6, 0, 0, 0, 0)
    # The median is a sixth of the way through 6-15's delays (6 to 14).
    assert regression.delay_quantile(probabilities, minutes, 0.5) == pytest.approx([6 + 8 / 6])
    assert regression.delay_quantile(probabilities, minutes, 0.2) == pytest.approx([2.5])
    assert regression.delay_quantile(probabilities, minutes, 1.0) == pytest.approx([14])


def test_delay_quantile_skips_empty_bands():
    minutes = regression.band_minutes(one_band_each())
    probabilities = shares(0.5, 0, 0, 0, 0.5, 0)
    assert regression.delay_quantile(probabilities, minutes, 0.75) == pytest.approx([105])


def test_scores_measure_errors_in_minutes():
    result = regression.scores(np.array([0.0, 10, 20]), np.array([0.0, 4, 26]))
    assert result["mae"] == pytest.approx(4)
    assert result["rmse"] == pytest.approx(np.sqrt(24))
    assert result["within_5"] == pytest.approx(1 / 3)
    assert result["r2"] == pytest.approx(1 - 72 / (np.var([0, 4, 26]) * 3))


def test_scores_of_the_average_explain_nothing():
    actual = np.array([1.0, 2, 9])
    assert regression.scores(np.full(3, actual.mean()), actual)["r2"] == pytest.approx(0)


def test_regression_learns_who_is_late():
    model = regression.fit(with_delays(made_up(6000, 0), 0), with_delays(made_up(2000, 1), 1),
                           "squared_error", SMALL)
    test = regression.with_delay(with_delays(made_up(3000, 2), 2))
    predicted = model.predict(test)
    risky = (test["train_late_28d"] > 0.8).to_numpy()
    safe = (test["train_late_28d"] < 0.2).to_numpy()
    assert predicted[risky].mean() > predicted[safe].mean() + 3


def test_evaluate_compares_every_method_on_the_test_days():
    frame = with_delays(made_up(12_000, 3), 3)
    split = regression.make_split(frame["day"])
    part = split.part(frame["day"])
    classifier = trees.fit(frame[part == "train"], frame[part == "valid"], SMALL)
    result = regression.evaluate(frame, classifier, SMALL)
    table = result["scores"]
    assert list(table.columns) == ["mae", "rmse", "r2", "within_5"]
    assert "bands → median" in table.index and "regression, squared error" in table.index
    assert table.loc["overall average", "r2"] < table.loc["regression, squared error", "r2"]
    assert list(result["by_band"].index) == [b for b in BANDS if b != "cancelled"]
    assert 0 < result["middle_half"]["inside"] < 1


def test_connect_read_only_refuses_writes(tmp_path):
    path = tmp_path / "db.duckdb"
    connect(path).close()
    conn = connect(path, read_only=True)
    with pytest.raises(Exception, match="read-only"):
        conn.execute("CREATE TABLE t (x INT)")
