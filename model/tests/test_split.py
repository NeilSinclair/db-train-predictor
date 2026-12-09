"""Tests for the time split."""

from datetime import date, timedelta

import pandas as pd
import pytest

from db_model.split import complete_days, final_split, make_split


def days(first: date, count: int, per_day: int = 10) -> list[date]:
    """``per_day`` stops on each of ``count`` days from ``first``.

    Args:
        first: The first day.
        count: How many days.
        per_day: Stops per day.

    Returns:
        One day per stop.
    """
    return [first + timedelta(days=i) for i in range(count) for _ in range(per_day)]


def test_partial_first_and_last_days_are_left_out():
    stops = pd.Series(days(date(2026, 10, 20), 1, 3) + days(date(2026, 10, 21), 30)
                      + days(date(2026, 11, 20), 1, 2))
    assert complete_days(stops) == (date(2026, 10, 21), date(2026, 11, 19))


def test_the_split_puts_the_test_days_last():
    split = make_split(pd.Series(days(date(2026, 10, 21), 49)))  # 21 Oct - 8 Dec
    assert split.test == (date(2026, 11, 25), date(2026, 12, 8))
    assert split.valid == (date(2026, 11, 18), date(2026, 11, 24))
    assert split.train == (date(2026, 10, 21), date(2026, 11, 17))


def test_each_day_lands_in_one_part():
    stops = pd.Series(days(date(2026, 10, 20), 1, 3) + days(date(2026, 10, 21), 49))
    split = make_split(stops)
    part = split.part(pd.to_datetime(stops))
    assert part.isna().sum() == 3  # the partial first day
    assert part.value_counts().to_dict() == {"train": 280, "valid": 70, "test": 140}


def test_too_few_days_are_refused():
    with pytest.raises(ValueError):
        make_split(pd.Series(days(date(2026, 10, 21), 25)))


def test_final_split_validates_on_the_last_week_and_trains_on_the_rest():
    days = pd.Series([date(2026, 10, 20) + timedelta(days=i) for i in range(30) for _ in range(10)])
    train, valid = final_split(days)
    assert train == (date(2026, 10, 20), date(2026, 11, 11))
    assert valid == (date(2026, 11, 12), date(2026, 11, 18))


def test_final_split_needs_a_week_of_training_days():
    days = pd.Series([date(2026, 10, 20) + timedelta(days=i) for i in range(13)])
    with pytest.raises(ValueError, match="6 training days"):
        final_split(days)
