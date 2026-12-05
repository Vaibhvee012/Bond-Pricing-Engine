"""Tests for business-day calendars and date adjustment."""

from datetime import date

import pytest

from bondengine.calendar import BusinessDayConvention, Calendar


def test_calendar_is_frozen_and_hashable() -> None:
    calendar = Calendar(
        holidays={date(2024, 1, 1)},
        weekend={5, 6},
    )
    equivalent = Calendar(
        holidays=frozenset({date(2024, 1, 1)}),
        weekend=frozenset({5, 6}),
    )

    assert calendar == equivalent
    assert hash(calendar) == hash(equivalent)
    with pytest.raises(AttributeError):
        calendar.holidays = frozenset()  # type: ignore[misc]


def test_calendar_defaults_to_saturday_and_sunday_weekend() -> None:
    calendar = Calendar()

    assert calendar.is_business_day(date(2024, 1, 5))
    assert not calendar.is_business_day(date(2024, 1, 6))
    assert not calendar.is_business_day(date(2024, 1, 7))


def test_none_convention_does_not_adjust() -> None:
    calendar = Calendar()
    saturday = date(2024, 1, 6)

    assert BusinessDayConvention.NONE.adjust(saturday, calendar) == saturday


@pytest.mark.parametrize(
    ("convention", "expected"),
    [
        (BusinessDayConvention.FOLLOWING, date(2024, 1, 8)),
        (BusinessDayConvention.PRECEDING, date(2024, 1, 5)),
        (BusinessDayConvention.MODIFIED_FOLLOWING, date(2024, 1, 8)),
    ],
)
def test_convention_adjusts_weekend_dates(
    convention: BusinessDayConvention, expected: date
) -> None:
    assert convention.adjust(date(2024, 1, 6), Calendar()) == expected


def test_adjustment_skips_holidays() -> None:
    calendar = Calendar(holidays={date(2024, 1, 8)})

    assert BusinessDayConvention.FOLLOWING.adjust(
        date(2024, 1, 6), calendar
    ) == date(2024, 1, 9)


def test_modified_following_never_rolls_into_next_month() -> None:
    calendar = Calendar()

    adjusted = BusinessDayConvention.MODIFIED_FOLLOWING.adjust(
        date(2024, 8, 31), calendar
    )

    assert adjusted == date(2024, 8, 30)
    assert (adjusted.year, adjusted.month) == (2024, 8)


def test_modified_following_uses_preceding_when_following_hits_next_month() -> None:
    calendar = Calendar(holidays={date(2024, 8, 30)})

    adjusted = BusinessDayConvention.MODIFIED_FOLLOWING.adjust(
        date(2024, 8, 31), calendar
    )

    assert adjusted == date(2024, 8, 29)


def test_invalid_weekend_weekday_is_rejected() -> None:
    with pytest.raises(ValueError, match="integers from 0 to 6"):
        Calendar(weekend={7})


def test_weekday_boolean_is_not_accepted() -> None:
    with pytest.raises(ValueError, match="integers from 0 to 6"):
        Calendar(weekend={True})
