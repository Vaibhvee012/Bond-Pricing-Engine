"""Hypothesis properties over valid randomly generated bond term sheets."""

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

import numpy as np
import pytest
from hypothesis import given, settings, strategies as st

from bondengine.batch import BondBatch
from bondengine.conventions import YieldConvention
from bondengine.daycount import DayCount
from bondengine.reference import dirty_price as reference_dirty_price
from bondengine.schedule import Bond, build_schedule, settled_flows


def _shift_months(day: date, months: int) -> date:
    month_index = day.year * 12 + day.month - 1 + months
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


@st.composite
def bond_cases(draw: st.DrawFn) -> tuple[Bond, date, Decimal]:
    frequency = draw(st.sampled_from((1, 2, 4, 12)))
    periods = draw(st.integers(min_value=2, max_value=12))
    coupon_bps = draw(st.integers(min_value=0, max_value=1_000))
    day_count = draw(st.sampled_from(tuple(DayCount)))
    issue = date(2020, 1, 1)
    period_months = 12 // frequency
    maturity = _shift_months(issue, periods * period_months)
    amortization = ()
    if periods > 2 and draw(st.booleans()):
        amort_period = draw(st.integers(min_value=1, max_value=periods - 1))
        amort_date = _shift_months(issue, amort_period * period_months)
        fraction_bps = draw(st.integers(min_value=1, max_value=5_000))
        amortization = ((amort_date, Decimal(fraction_bps) / Decimal(10_000)),)
    bond = Bond(
        id=f"hypothesis-{frequency}-{periods}-{coupon_bps}",
        coupon_rate=Decimal(coupon_bps) / Decimal(10_000),
        issue_date=issue,
        maturity=maturity,
        frequency=frequency,
        day_count=day_count,
        amortization=amortization,
    )
    first_coupon = _shift_months(issue, period_months)
    max_settle_offset = (first_coupon - issue).days - 1
    settle = issue + timedelta(
        days=draw(st.integers(min_value=0, max_value=max_settle_offset))
    )
    yield_rate = Decimal(
        draw(st.integers(min_value=0, max_value=1_000))
    ) / Decimal(10_000)
    return bond, settle, yield_rate


@settings(max_examples=40, deadline=None)
@given(case=bond_cases())
def test_price_strictly_decreases_in_yield(case: tuple[Bond, date, Decimal]) -> None:
    bond, settle, _ = case
    flows = settled_flows(bond, settle)
    batch = BondBatch((flows,), YieldConvention.STREET)

    lower_price = batch.dirty(-0.25)[0]
    higher_price = batch.dirty(0.25)[0]

    assert lower_price > higher_price


@settings(max_examples=40, deadline=None)
@given(case=bond_cases())
def test_zero_yield_equals_undiscounted_cash_flow_sum(
    case: tuple[Bond, date, Decimal],
) -> None:
    bond, settle, _ = case
    flows = settled_flows(bond, settle)
    batch = BondBatch((flows,), YieldConvention.STREET)
    undiscounted_sum = sum((period.total for period in flows.cashflows), Fraction())

    assert batch.dirty(0.0)[0] == pytest.approx(float(undiscounted_sum), abs=1e-12)


@settings(max_examples=40, deadline=None)
@given(case=bond_cases())
def test_accrued_interest_does_not_exceed_next_coupon(
    case: tuple[Bond, date, Decimal],
) -> None:
    bond, settle, _ = case
    flows = settled_flows(bond, settle)

    assert flows.cashflows
    assert 0 <= flows.accrued_interest <= flows.cashflows[0].interest


@settings(max_examples=40, deadline=None)
@given(case=bond_cases())
def test_price_yield_round_trip(case: tuple[Bond, date, Decimal]) -> None:
    bond, settle, yield_rate = case
    flows = settled_flows(bond, settle)
    batch = BondBatch((flows,), YieldConvention.STREET)
    original = float(yield_rate)
    price = batch.dirty(original)

    solution = batch.solve_yield(price)

    assert solution.converged[0]
    assert solution.yields[0] == pytest.approx(original, abs=2e-10)


@settings(max_examples=40, deadline=None)
@given(case=bond_cases())
def test_batch_price_matches_decimal_oracle(case: tuple[Bond, date, Decimal]) -> None:
    bond, settle, yield_rate = case
    flows = settled_flows(bond, settle)
    batch = BondBatch((flows,), YieldConvention.STREET)

    actual = batch.dirty(float(yield_rate))[0]
    expected = float(
        reference_dirty_price(
            flows,
            yield_rate,
            bond.frequency,
            YieldConvention.STREET,
        )
    )

    assert actual == pytest.approx(expected, rel=2e-14, abs=2e-13)


@settings(max_examples=40, deadline=None)
@given(case=bond_cases())
def test_principal_cash_flows_conserve_original_face(
    case: tuple[Bond, date, Decimal],
) -> None:
    bond, _, _ = case
    schedule = build_schedule(bond)

    assert sum((period.principal for period in schedule), Fraction()) == 100
