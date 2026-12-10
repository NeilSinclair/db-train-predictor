"""Scores band probabilities against what happened.

Probabilities are arrays with one row per stop and one column per band,
in ``features.BANDS`` order. The scores:

- **Log loss, in bits:** the average of -log2 of the probability given to
  the band that happened. Lower is better; predicting the overall band
  shares for everyone is the reference.
- **Uncertainty removed:** how much lower the log loss is than the
  reference's, as a share of it.
- **AUC, late or not:** pick a stop that was late (6+ minutes or
  cancelled) and one that wasn't; how often the model gave the late one
  the higher P(late). 0.5 is a coin flip, 1 always right.
- **Brier score, late or not:** the mean squared error of P(late).
"""

import numpy as np
import pandas as pd

from db_model.features import BANDS

ON_TIME = BANDS.index("on time")


def band_indices(bands: pd.Series) -> np.ndarray:
    """Turns band names into column indices.

    Args:
        bands: Band names, as in ``BANDS``.

    Returns:
        The index of each band.

    Raises:
        ValueError: If a band isn't one of ``BANDS``.
    """
    index = pd.Series(bands).map({b: i for i, b in enumerate(BANDS)})
    if index.isna().any():
        raise ValueError(f"Unknown bands: {sorted(set(pd.Series(bands)[index.isna()]))}")
    return index.to_numpy(dtype=int)


def log_loss(probabilities: np.ndarray, bands: pd.Series) -> float:
    """Mean negative log2 probability of the band that happened.

    Args:
        probabilities: One row per stop, one column per band.
        bands: The band each stop ended up in.

    Returns:
        The log loss in bits.
    """
    index = band_indices(bands)
    chosen = probabilities[np.arange(len(index)), index]
    return float(-np.mean(np.log2(np.clip(chosen, 1e-12, 1))))


def late_probability(probabilities: np.ndarray) -> np.ndarray:
    """P(6+ minutes late or cancelled): everything but "on time".

    Args:
        probabilities: One row per stop, one column per band.

    Returns:
        One probability per stop.
    """
    return 1 - probabilities[:, ON_TIME]


def is_late(bands: pd.Series) -> np.ndarray:
    """Whether each stop was 6+ minutes late or cancelled.

    Args:
        bands: The band each stop ended up in.

    Returns:
        A boolean array.
    """
    return band_indices(bands) != ON_TIME


def auc(scores: np.ndarray, positive: np.ndarray) -> float:
    """Area under the ROC curve, counting ties as half.

    Args:
        scores: Higher means more likely positive.
        positive: Whether each case is positive.

    Returns:
        The chance that a random positive scores above a random negative.

    Raises:
        ValueError: If there are no positives or no negatives.
    """
    positive = np.asarray(positive, dtype=bool)
    n_pos, n_neg = positive.sum(), (~positive).sum()
    if n_pos == 0 or n_neg == 0:
        raise ValueError("AUC needs both positives and negatives")
    ranks = pd.Series(scores).rank(method="average").to_numpy()
    return float((ranks[positive].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def summary(probabilities: np.ndarray, bands: pd.Series, reference: np.ndarray) -> dict:
    """The headline scores of one set of predictions.

    Args:
        probabilities: One row per stop, one column per band.
        bands: The band each stop ended up in.
        reference: The overall band shares to compare with, one per band.

    Returns:
        ``stops``, ``log_loss`` (bits), ``uncertainty_removed`` (share of
        the reference's log loss), ``auc_late`` and ``brier_late``.
    """
    loss = log_loss(probabilities, bands)
    reference_loss = log_loss(np.tile(reference, (len(bands), 1)), bands)
    p_late, late = late_probability(probabilities), is_late(bands)
    return {
        "stops": len(bands),
        "log_loss": loss,
        "uncertainty_removed": 1 - loss / reference_loss,
        "auc_late": auc(p_late, late),
        "brier_late": float(np.mean((p_late - late) ** 2)),
    }


def event_calibration(predicted: np.ndarray, happened: np.ndarray, groups: int = 10) -> pd.DataFrame:
    """Predicted chance of an event against how often it happened.

    Stops are sorted by predicted chance and cut into ``groups`` of equal
    size; in a calibrated model the two columns agree in every group.

    Args:
        predicted: The predicted chance of the event, one per stop.
        happened: Whether the event happened, one per stop.
        groups: How many groups.

    Returns:
        One row per group: ``stops``, ``predicted`` and ``observed``.
    """
    frame = pd.DataFrame({"predicted": predicted, "observed": np.asarray(happened, dtype=float)})
    frame["group"] = pd.qcut(frame["predicted"].rank(method="first"), groups, labels=False)
    return (frame.groupby("group")
            .agg(stops=("observed", "size"), predicted=("predicted", "mean"), observed=("observed", "mean"))
            .reset_index(drop=True))


def calibration(probabilities: np.ndarray, bands: pd.Series, groups: int = 10) -> pd.DataFrame:
    """Predicted against observed P(late), in groups of equal size.

    Args:
        probabilities: One row per stop, one column per band.
        bands: The band each stop ended up in.
        groups: How many groups.

    Returns:
        One row per group: ``stops``, ``predicted`` and ``observed``.
    """
    return event_calibration(late_probability(probabilities), is_late(bands), groups)


def band_calibration(probabilities: np.ndarray, bands: pd.Series, groups: int = 10) -> pd.DataFrame:
    """How well each band's probability is calibrated on its own.

    For each band, stops are sorted by that band's probability and cut
    into ``groups`` of equal size, as in ``event_calibration``.

    Args:
        probabilities: One row per stop, one column per band.
        bands: The band each stop ended up in.
        groups: How many groups.

    Returns:
        One row per band, in ``BANDS`` order: ``predicted`` and
        ``observed`` (overall shares), ``error`` (the stop-weighted mean
        gap between predicted and observed over the groups), and
        ``top_predicted`` and ``top_observed`` (the group with the highest
        predicted chance, where a rare band's warnings live).
    """
    index = band_indices(bands)
    rows = []
    for column, band in enumerate(BANDS):
        table = event_calibration(probabilities[:, column], index == column, groups)
        gap = (table["predicted"] - table["observed"]).abs()
        rows.append({
            "band": band,
            "predicted": float(probabilities[:, column].mean()),
            "observed": float(np.mean(index == column)),
            "error": float(np.average(gap, weights=table["stops"])),
            "top_predicted": float(table["predicted"].iloc[-1]),
            "top_observed": float(table["observed"].iloc[-1]),
        })
    return pd.DataFrame(rows).set_index("band")
