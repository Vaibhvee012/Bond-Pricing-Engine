"""Tests for exact bond day-count calculations."""

from datetime import date, timedelta
from fractions import Fraction

import pytest
from hypothesis import given, strategies as st

from bondengine.daycount import DayCount, year_fraction
from bondengine.errors import ScheduleError


def test_30_360_bond_basis_known_values() -> None:
    assert year_fraction(
        DayCount.THIRTY_360, date(2024, 1, 31), date(2024, 2, 29)
    ) == Fraction(29, 360)
    assert year_fraction(
        "Bond Basis", date(2024, 2, 29), date(2024, 3, 31)
    ) == Fraction(32, 360)


def test_30e_360_known_value() -> None:
    assert year_fraction(
        "30E/360", date(2024, 1, 31), date(2024, 2, 29)
    ) == Fraction(29, 360)
    assert year_fraction(
        DayCount.THIRTY_E_360, date(2024, 2, 29), date(2024, 3, 31)
    ) == Fraction(31, 360)


@pytest.mark.parametrize(
    ("convention", "expected"),
    [
        (DayCount.ACT_360, Fraction(1, 360)),
        (DayCount.ACT_365F, Fraction(1, 365)),
    ],
)
def test_actual_conventions_known_values(
    convention: DayCount, expected: Fraction
) -> None:
    assert year_fraction(convention, date(2024, 1, 1), date(2024, 1, 2)) == expected


def test_act_act_isda_splits_at_leap_year_boundary() -> None:
    actual = year_fraction(
        DayCount.ACT_ACT_ISDA, date(2019, 7, 1), date(2020, 7, 1)
    )
    expected = Fraction(184, 365) + Fraction(182, 366)

    assert actual == expected


@pytest.mark.parametrize(
    "convention",
    [
        DayCount.ACT_360,
        DayCount.ACT_365F,
        DayCount.ACT_ACT_ISDA,
    ],
)
@given(
    start_offset=st.integers(min_value=0, max_value=20_000),
    first_length=st.integers(min_value=0, max_value=2_000),
    second_length=st.integers(min_value=0, max_value=2_000),
)
def test_actual_conventions_are_additive(
    convention: DayCount,
    start_offset: int,
    first_length: int,
    second_length: int,
) -> None:
    start = date(1980, 1, 1) + timedelta(days=start_offset)
    middle = start + timedelta(days=first_length)
    end = middle + timedelta(days=second_length)

    assert year_fraction(convention, start, end) == (
        year_fraction(convention, start, middle)
        + year_fraction(convention, middle, end)
    )


def test_act_act_icma_uses_reference_period_and_frequency() -> None:
    assert year_fraction(
        DayCount.ACT_ACT_ICMA,
        date(2024, 1, 1),
        date(2024, 4, 1),
        date(2024, 1, 1),
        date(2024, 7, 1),
        2,
    ) == Fraction(1, 4)


def test_act_act_isda_handles_last_supported_calendar_year() -> None:
    assert year_fraction(
        DayCount.ACT_ACT_ISDA, date(9999, 1, 1), date(9999, 12, 31)
    ) == Fraction(364, 365)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({}, "requires ref_start, ref_end, and freq"),
        (
            {
                "ref_start": date(2024, 7, 1),
                "ref_end": date(2024, 1, 1),
                "freq": 2,
            },
            "positive length",
        ),
        (
            {
                "ref_start": date(2024, 1, 1),
                "ref_end": date(2024, 7, 1),
                "freq": 5,
            },
            "positive divisor of 12",
        ),
        (
            {
                "ref_start": date(2024, 2, 1),
                "ref_end": date(2024, 7, 1),
                "freq": 2,
            },
            "must lie within",
        ),
    ],
)
def test_act_act_icma_validates_reference_period(
    kwargs: dict[str, date | int], message: str
) -> None:
    with pytest.raises(ScheduleError, match=message):
        year_fraction(
            DayCount.ACT_ACT_ICMA,
            date(2024, 1, 1),
            date(2024, 4, 1),
            **kwargs,
        )


def test_rejects_reversed_dates() -> None:
    with pytest.raises(ScheduleError, match="must not precede"):
        year_fraction(DayCount.ACT_365F, date(2024, 1, 2), date(2024, 1, 1))


@pytest.mark.parametrize(
    ("alias", "expected"),
    [
        ("30/360 Bond Basis", DayCount.THIRTY_360),
        ("30/360 (ISDA bond basis)", DayCount.THIRTY_360),
        ("actual/360", DayCount.ACT_360),
        ("ACTUAL/365 FIXED", DayCount.ACT_365F),
        ("Actual/Actual ISDA", DayCount.ACT_ACT_ISDA),
        ("Actual/Actual ICMA", DayCount.ACT_ACT_ICMA),
    ],
)
def test_parses_convention_aliases(alias: str, expected: DayCount) -> None:
    assert DayCount.parse(alias) is expected
