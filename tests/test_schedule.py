"""Tests for bond schedules and settlement-relative cash flows."""

from datetime import date
from decimal import Decimal
from fractions import Fraction

import pytest

from bondengine.calendar import BusinessDayConvention, Calendar
from bondengine.daycount import DayCount
from bondengine.errors import ScheduleError, TermSheetError
from bondengine.schedule import Bond, build_schedule, settled_flows


def make_bond(**overrides: object) -> Bond:
    terms: dict[str, object] = {
        "id": "test-bond",
        "coupon_rate": Decimal("0.06"),
        "issue_date": date(2024, 1, 15),
        "maturity": date(2026, 1, 15),
        "frequency": 2,
        "day_count": DayCount.ACT_ACT_ICMA,
    }
    terms.update(overrides)
    return Bond(**terms)  # type: ignore[arg-type]


def test_eom_schedule_keeps_coupon_dates_at_month_end() -> None:
    bond = make_bond(
        issue_date=date(2023, 8, 31),
        maturity=date(2025, 2, 28),
        eom=True,
    )

    periods = build_schedule(bond)

    assert [period.accrual_end for period in periods] == [
        date(2023, 8, 31),
        date(2024, 2, 29),
        date(2024, 8, 31),
        date(2025, 2, 28),
    ][1:]


def test_coupon_dates_are_computed_directly_from_maturity_without_drift() -> None:
    bond = make_bond(
        issue_date=date(2023, 1, 1),
        maturity=date(2025, 5, 31),
        frequency=4,
        day_count=DayCount.ACT_365F,
        eom=False,
    )

    assert [period.accrual_end for period in build_schedule(bond)] == [
        date(2023, 2, 28),
        date(2023, 5, 31),
        date(2023, 8, 31),
        date(2023, 11, 30),
        date(2024, 2, 29),
        date(2024, 5, 31),
        date(2024, 8, 31),
        date(2024, 11, 30),
        date(2025, 2, 28),
        date(2025, 5, 31),
    ]


def test_short_first_stub_uses_issue_date_and_notional_reference_period() -> None:
    bond = make_bond(
        issue_date=date(2024, 3, 15),
        maturity=date(2025, 1, 15),
        frequency=2,
        day_count=DayCount.ACT_ACT_ICMA,
    )

    first = build_schedule(bond)[0]

    assert first.accrual_start == date(2024, 3, 15)
    assert first.accrual_end == date(2024, 7, 15)
    assert first.reference_start == date(2024, 1, 15)
    assert first.reference_end == date(2024, 7, 15)
    assert first.accrual_fraction == Fraction(122, 182 * 2)


def test_amortization_reduces_outstanding_and_maturity_redemption() -> None:
    bond = make_bond(
        issue_date=date(2024, 1, 1),
        maturity=date(2025, 1, 1),
        frequency=2,
        day_count=DayCount.ACT_ACT_ICMA,
        coupon_rate=Decimal("0.06"),
        amortization=((date(2024, 7, 1), Decimal("0.25")),),
    )

    periods = build_schedule(bond)

    assert periods[0].principal == Fraction(25)
    assert periods[0].interest == Fraction(3)
    assert periods[1].interest == Fraction(9, 4)
    assert periods[1].principal == Fraction(75)


def test_settlement_on_coupon_date_has_no_accrued_interest() -> None:
    bond = make_bond(
        issue_date=date(2024, 1, 1),
        maturity=date(2025, 1, 1),
        frequency=2,
        day_count=DayCount.ACT_365F,
    )

    result = settled_flows(bond, date(2024, 7, 1))

    assert result.accrued_interest == 0
    assert result.pay_dates[0] == date(2025, 1, 1)
    assert result.n_street[0] == 1
    assert settled_flows(bond, date(2024, 7, 1)) is result


def test_adjusted_pay_date_and_exact_timings_are_returned() -> None:
    bond = make_bond(
        issue_date=date(2024, 1, 1),
        maturity=date(2025, 1, 31),
        frequency=4,
        day_count=DayCount.ACT_365F,
        pay_adjust=BusinessDayConvention.FOLLOWING,
        calendar=Calendar(holidays={date(2024, 4, 30)}),
    )

    result = settled_flows(bond, date(2024, 2, 1))

    assert result.pay_dates[0] == date(2024, 5, 1)
    assert result.t_act365[0] == Fraction(90, 365)


@pytest.mark.parametrize(
    ("settle", "message"),
    [
        (date(2023, 12, 31), "before issue_date"),
        (date(2026, 1, 15), "before maturity"),
        (date(2026, 1, 16), "before maturity"),
    ],
)
def test_rejects_settlement_outside_bond_life(settle: date, message: str) -> None:
    bond = make_bond()

    with pytest.raises(ScheduleError, match=message):
        settled_flows(bond, settle)


def test_rejects_settlement_between_preceding_pay_date_and_accrual_end() -> None:
    bond = make_bond(
        issue_date=date(2024, 1, 1),
        maturity=date(2024, 8, 31),
        frequency=12,
        day_count=DayCount.ACT_365F,
        pay_adjust=BusinessDayConvention.PRECEDING,
        calendar=Calendar(holidays={date(2024, 8, 30)}),
    )

    with pytest.raises(ScheduleError, match="between adjusted pay date"):
        settled_flows(bond, date(2024, 8, 30))


@pytest.mark.parametrize(
    "overrides",
    [
        {"frequency": 3},
        {"coupon_rate": Decimal("-0.01")},
        {"coupon_rate": Decimal("NaN")},
        {"maturity": date(2024, 1, 15)},
        {"amortization": ((date(2024, 2, 1), Decimal("0.1")),)},
        {
            "amortization": (
                (date(2024, 7, 15), Decimal("0.6")),
                (date(2025, 1, 15), Decimal("0.5")),
            )
        },
    ],
)
def test_bond_rejects_invalid_terms(overrides: dict[str, object]) -> None:
    with pytest.raises(TermSheetError):
        make_bond(**overrides)
