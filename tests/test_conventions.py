"""Tests for yield-convention exponent selection."""

from datetime import date
from decimal import Decimal
from fractions import Fraction

import pytest

from bondengine.conventions import YieldConvention
from bondengine.errors import PricingError
from bondengine.schedule import Bond, settled_flows
from bondengine.daycount import DayCount


def test_street_uses_frequency_and_coupon_period_counts() -> None:
    bond = Bond(
        id="semiannual",
        coupon_rate=Decimal("0.04"),
        issue_date=date(2024, 1, 1),
        maturity=date(2025, 1, 1),
        frequency=2,
        day_count=DayCount.ACT_365F,
    )
    flows = settled_flows(bond, date(2024, 1, 1))

    assert YieldConvention.STREET.compounding_frequency(2) == 2
    assert YieldConvention.STREET.exponents(flows) == (Fraction(1), Fraction(2))


def test_xirr_uses_m_one_and_actual_days_over_365() -> None:
    bond = Bond(
        id="annual",
        coupon_rate=Decimal("0.04"),
        issue_date=date(2024, 1, 1),
        maturity=date(2025, 1, 1),
        frequency=1,
        day_count=DayCount.ACT_365F,
    )
    flows = settled_flows(bond, date(2024, 1, 1))

    assert YieldConvention.XIRR.compounding_frequency(1) == 1
    assert YieldConvention.XIRR.exponents(flows) == (Fraction(366, 365),)


def test_street_rejects_unsupported_and_boolean_frequencies() -> None:
    with pytest.raises(PricingError, match="frequency"):
        YieldConvention.STREET.compounding_frequency(3)
    with pytest.raises(PricingError, match="frequency"):
        YieldConvention.STREET.compounding_frequency(True)
