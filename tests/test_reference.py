"""Tests for the Decimal reference pricing engine."""

from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction

import numpy as np
import pytest

from bondengine.conventions import YieldConvention
from bondengine.daycount import DayCount
from bondengine.errors import PricingError
from bondengine.reference import (
    clean_price,
    dirty_price,
    risk,
    round_quote,
    solve_yield,
)
from bondengine.schedule import Bond, SettledFlows, settled_flows


def bond_flows(
    *,
    coupon: str,
    years: int,
    frequency: int = 1,
    settle: date = date(2024, 1, 1),
) -> tuple[Bond, SettledFlows]:
    bond = Bond(
        id="reference-test",
        coupon_rate=Decimal(coupon),
        issue_date=date(2024, 1, 1),
        maturity=date(2024 + years, 1, 1),
        frequency=frequency,
        day_count=DayCount.ACT_ACT_ICMA,
    )
    return bond, settled_flows(bond, settle)


def test_three_year_bond_matches_textbook_hand_calculation() -> None:
    _, flows = bond_flows(coupon="0.06", years=3)
    yield_rate = Decimal("0.05")

    with localcontext() as context:
        context.prec = 60
        actual = dirty_price(flows, yield_rate, 1)
        expected = (
            Decimal(6) / Decimal("1.05")
            + Decimal(6) / Decimal("1.05") ** 2
            + Decimal(106) / Decimal("1.05") ** 3
        )

    assert abs(actual - expected) < Decimal("1e-55")


def test_par_coupon_bond_prices_at_100_when_coupon_equals_yield() -> None:
    _, flows = bond_flows(coupon="0.06", years=5, frequency=2)

    assert abs(dirty_price(flows, Decimal("0.06"), 2) - Decimal(100)) < Decimal("1e-55")


def test_zero_coupon_price_matches_closed_form_and_yield_solver() -> None:
    bond = Bond(
        id="zero-coupon",
        coupon_rate=Decimal(0),
        issue_date=date(2023, 1, 1),
        maturity=date(2024, 12, 31),
        frequency=1,
        day_count=DayCount.ACT_365F,
    )
    flows = settled_flows(bond, date(2023, 1, 1))
    yield_rate = Decimal("0.04")
    with localcontext() as context:
        context.prec = 60
        expected = Decimal(100) / Decimal("1.04") ** 2

    price = dirty_price(flows, yield_rate, 1, YieldConvention.XIRR)
    solved = solve_yield(
        flows, expected, 1, YieldConvention.XIRR, x0=Decimal("0.03")
    )

    assert abs(price - expected) < Decimal("1e-55")
    assert abs(solved - yield_rate) < Decimal("1e-35")


def test_clean_price_subtracts_accrued_interest() -> None:
    bond = Bond(
        id="accrued",
        coupon_rate=Decimal("0.08"),
        issue_date=date(2024, 1, 1),
        maturity=date(2025, 1, 1),
        frequency=2,
        day_count=DayCount.ACT_365F,
    )
    flows = settled_flows(bond, date(2024, 4, 1))

    with localcontext() as context:
        context.prec = 60
        expected_accrued = Decimal(8) * Decimal(91) / 365
        expected_clean = dirty_price(flows, Decimal("0.08"), 2) - expected_accrued
    actual = clean_price(flows, Decimal("0.08"), 2)
    assert abs(actual - expected_clean) < Decimal("1e-55")


def test_xirr_uses_actual_365_time_exponents() -> None:
    bond = Bond(
        id="xirr-zero",
        coupon_rate=Decimal(0),
        issue_date=date(2023, 1, 1),
        maturity=date(2024, 12, 31),
        frequency=1,
        day_count=DayCount.ACT_365F,
    )
    flows = settled_flows(bond, date(2023, 1, 1))

    actual = dirty_price(flows, Decimal("0.10"), 1, YieldConvention.XIRR)
    with localcontext() as context:
        context.prec = 60
        expected = Decimal(100) / Decimal("1.10") ** Decimal(2)

    assert abs(actual - expected) < Decimal("1e-55")


def test_risk_metrics_are_positive_for_positive_yield_cash_flows() -> None:
    _, flows = bond_flows(coupon="0.05", years=3)

    metrics = risk(flows, Decimal("0.04"), 1)

    assert metrics.macaulay_duration > 0
    assert metrics.modified_duration > 0
    assert metrics.convexity > 0
    assert metrics.dv01 > 0


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal("1.23445"), Decimal("1.2345")),
        (Decimal("-1.23445"), Decimal("-1.2345")),
        (np.float64(1.23445), Decimal("1.2345")),
        (Fraction(1, 3), Decimal("0.3333")),
    ],
)
def test_round_quote_uses_half_up(value: object, expected: Decimal) -> None:
    assert round_quote(value) == expected  # type: ignore[arg-type]


def test_dirty_price_rejects_yield_at_or_below_compounding_boundary() -> None:
    _, flows = bond_flows(coupon="0.05", years=2)

    with pytest.raises(PricingError, match="greater than negative"):
        dirty_price(flows, Decimal("-1"), 1)


def test_yield_solver_rejects_non_positive_target() -> None:
    _, flows = bond_flows(coupon="0.05", years=2)

    with pytest.raises(PricingError, match="must be positive"):
        solve_yield(flows, Decimal(0), 1)


def test_street_convention_requires_supported_frequency() -> None:
    _, flows = bond_flows(coupon="0.05", years=2)

    with pytest.raises(PricingError, match="frequency"):
        dirty_price(flows, Decimal("0.05"), 3)


def test_round_quote_rejects_non_finite_values() -> None:
    with pytest.raises(PricingError, match="finite"):
        round_quote(Decimal("NaN"))
