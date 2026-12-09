"""Splits the labelled stops by time into training, validation and test days.

Never at random: the same train on neighbouring days would land on both
sides (D22). The validation days come after the training days and fit
whatever is tuned (e.g. the baseline's smoothing, D22's calibration); the
test days come last and are only scored.

Only complete days are used. The first collected day and the day of the
backup are partial, so a day counts as complete when it has at least half
the median number of stops per day, and the split runs from the first to
the last complete day.
"""

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

TEST_DAYS = 14
VALID_DAYS = 7


@dataclass(frozen=True)
class Split:
    """First and last day (inclusive) of each part."""

    train: tuple[date, date]
    valid: tuple[date, date]
    test: tuple[date, date]

    def part(self, days: pd.Series) -> pd.Series:
        """Names the part each day falls in.

        Args:
            days: German local service days.

        Returns:
            ``"train"``, ``"valid"``, ``"test"``, or None outside the split.
        """
        days = pd.to_datetime(days).dt.date
        part = pd.Series(None, index=days.index, dtype=object)
        for name in ("train", "valid", "test"):
            first, last = getattr(self, name)
            part[(days >= first) & (days <= last)] = name
        return part


def complete_days(days: pd.Series) -> tuple[date, date]:
    """Finds the first and last complete day.

    Args:
        days: The service day of every stop.

    Returns:
        The first and last day with at least half the median stops per day.
    """
    counts = pd.to_datetime(days).dt.date.value_counts()
    full = counts[counts >= counts.median() / 2].index
    return min(full), max(full)


def make_split(days: pd.Series, test_days: int = TEST_DAYS, valid_days: int = VALID_DAYS) -> Split:
    """Splits the complete days: the last ``test_days`` for testing, the
    ``valid_days`` before them for validation, everything earlier for training.

    Args:
        days: The service day of every stop.
        test_days: How many days to test on.
        valid_days: How many days to validate on.

    Returns:
        The split.

    Raises:
        ValueError: If fewer than a week of training days would be left.
    """
    first, last = complete_days(days)
    test_start = last - timedelta(days=test_days - 1)
    valid_start = test_start - timedelta(days=valid_days)
    train_end = valid_start - timedelta(days=1)
    if (train_end - first).days + 1 < 7:
        raise ValueError(f"Only {(train_end - first).days + 1} training days from {first} to {last}")
    return Split(train=(first, train_end), valid=(valid_start, test_start - timedelta(days=1)),
                 test=(test_start, last))


def final_split(days: pd.Series, valid_days: int = VALID_DAYS) -> tuple[tuple[date, date], tuple[date, date]]:
    """Splits the complete days for the model the app uses: no test days.

    The last ``valid_days`` stop the training early and fit D22's
    calibration, which D22 says should follow the latest week; every
    earlier complete day trains.

    Args:
        days: The service day of every stop.
        valid_days: How many days to validate on.

    Returns:
        The first and last training day, and the first and last
        validation day.

    Raises:
        ValueError: If fewer than a week of training days would be left.
    """
    first, last = complete_days(days)
    valid_start = last - timedelta(days=valid_days - 1)
    train_end = valid_start - timedelta(days=1)
    if (train_end - first).days + 1 < 7:
        raise ValueError(f"Only {(train_end - first).days + 1} training days from {first} to {last}")
    return (first, train_end), (valid_start, last)
