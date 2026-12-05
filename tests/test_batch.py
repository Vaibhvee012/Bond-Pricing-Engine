"""Tests for vectorized float64 batch pricing."""

from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from bondengine.batch import BondBatch
from bondengine.conventions import YieldConvention
from bondengine.daycount import DayCount
from bondengine.errors import PricingError
from bondengine.reference import dirty_price as reference_dirty_price
from bondengine.reference import risk as reference_risk
from bondengine.schedule import Bond, SettledFlows, settled_flows


def make_flows(
    identifier: str,
    coupon: str,
    maturity: date,
    frequency: int,
    settle: date = date(2024, 1, 1),
) -> SettledFlows:
    bond = Bond(
        id=identifier,
        coupon_rate=Decimal(coupon),
        issue_date=date(2024, 1, 1),
        maturity=maturity,
        frequency=frequency,
        day_count=DayCount.ACT_ACT_ICMA,
    )
    return settled_flows(bond, settle)


@pytest.mark.parametrize("convention", [YieldConvention.STREET, YieldConvention.XIRR])
def test_batch_prices_match_reference(convention: YieldConvention) -> None:
    flows = (
        make_flows("three-year", "0.06", date(2027, 1, 1), 2),
        make_flows("two-year", "0.04", date(2026, 1, 1), 1),
    )
    batch = BondBatch(flows, convention)
    yields = np.array([0.05, 0.03], dtype=np.float64)

    actual = batch.dirty(yields)
    expected = np.array(
        [
            float(reference_dirty_price(flow, Decimal(str(y)), flow.frequency, convention))
            for flow, y in zip(flows, yields, strict=True)
        ],
        dtype=np.float64,
    )

    np.testing.assert_allclose(actual, expected, rtol=2e-15, atol=2e-14)


def test_padding_is_exact_zero_and_outputs_are_float64() -> None:
    flows = (
        make_flows("long", "0.05", date(2027, 1, 1), 2),
        make_flows("short", "0.03", date(2025, 1, 1), 1),
    )
    batch = BondBatch(flows, YieldConvention.STREET)

    assert batch.cashflows.dtype == np.float64
    assert batch.exponents.dtype == np.float64
    assert batch.cashflows.shape[0] == 2
    short_length = len(flows[1].cashflows)
    assert np.array_equal(
        batch.cashflows[1, short_length:],
        np.zeros(batch.cashflows.shape[1] - short_length, dtype=np.float64),
    )
    assert np.array_equal(
        batch.exponents[1, short_length:],
        np.zeros(batch.exponents.shape[1] - short_length, dtype=np.float64),
    )


def test_batch_clean_prices_subtract_accrued_interest() -> None:
    flows = (
        make_flows("accrued", "0.08", date(2025, 1, 1), 2, date(2024, 4, 1)),
        make_flows("no-accrual", "0.04", date(2026, 1, 1), 1),
    )
    batch = BondBatch(flows, YieldConvention.STREET)

    np.testing.assert_allclose(
        batch.clean(0.06),
        batch.dirty(0.06) - batch.accrued_interest,
        rtol=0,
        atol=0,
    )


def test_batch_yield_round_trip() -> None:
    flows = (
        make_flows("one", "0.05", date(2027, 1, 1), 2),
        make_flows("two", "0.03", date(2026, 1, 1), 1),
        make_flows("three", "0.00", date(2025, 1, 1), 1),
    )
    batch = BondBatch(flows, YieldConvention.STREET)
    original_yields = np.array([0.04, 0.06, 0.025], dtype=np.float64)

    prices = batch.dirty(original_yields)
    solution = batch.solve_yield(prices)

    assert solution.converged.all()
    np.testing.assert_allclose(solution.require_all(), original_yields, atol=2e-11, rtol=0)


def test_xirr_batch_yield_round_trip() -> None:
    flows = (
        make_flows("xirr-1", "0.05", date(2027, 1, 1), 2),
        make_flows("xirr-2", "0.00", date(2026, 1, 1), 1),
    )
    batch = BondBatch(flows, YieldConvention.XIRR)
    original_yields = np.array([0.04, 0.03], dtype=np.float64)

    solution = batch.solve_yield(batch.dirty(original_yields))

    assert solution.converged.all()
    np.testing.assert_allclose(solution.yields, original_yields, atol=2e-11, rtol=0)


def test_analytic_risk_matches_finite_differences_and_reference() -> None:
    flows = (
        make_flows("risk", "0.06", date(2028, 1, 1), 2),
    )
    batch = BondBatch(flows, YieldConvention.STREET)
    y = 0.045
    step = 1e-4
    price = batch.dirty(y)[0]
    plus = batch.dirty(y + step)[0]
    minus = batch.dirty(y - step)[0]
    metrics = batch.risk(y)
    reference = reference_risk(flows[0], Decimal(str(y)), 2)

    modified_fd = -(plus - minus) / (2 * step * price)
    convexity_fd = (plus - 2 * price + minus) / (step * step * price)
    assert metrics.modified_duration[0] == pytest.approx(modified_fd, rel=2e-7)
    assert metrics.convexity[0] == pytest.approx(convexity_fd, rel=2e-6)
    assert metrics.dv01[0] == pytest.approx(price * modified_fd * 1e-4, rel=2e-7)
    assert metrics.macaulay_duration[0] == pytest.approx(
        float(reference.macaulay_duration), rel=2e-15
    )
    assert metrics.modified_duration[0] == pytest.approx(
        float(reference.modified_duration), rel=2e-15
    )
    assert metrics.convexity[0] == pytest.approx(float(reference.convexity), rel=2e-15)


def test_price_strictly_decreases_with_yield() -> None:
    batch = BondBatch(
        (make_flows("decreasing", "0.05", date(2027, 1, 1), 2),),
        YieldConvention.STREET,
    )
    yields = [-0.25, 0.0, 0.05, 0.1, 0.2]
    prices = np.array([batch.dirty(yield_rate)[0] for yield_rate in yields])

    assert np.all(np.diff(prices) < 0)


def test_pricing_is_deterministic_bit_for_bit() -> None:
    batch = BondBatch(
        (
            make_flows("det-1", "0.05", date(2027, 1, 1), 2),
            make_flows("det-2", "0.02", date(2028, 1, 1), 1),
        ),
        YieldConvention.STREET,
    )
    yields = np.array([0.035, 0.08])

    first = batch.dirty(yields)
    second = batch.dirty(yields)

    assert first.tobytes() == second.tobytes()
    assert batch.risk(yields).dv01.tobytes() == batch.risk(yields).dv01.tobytes()


def test_unsolvable_target_is_flagged_and_require_all_raises() -> None:
    batch = BondBatch(
        (make_flows("unsolvable", "0.05", date(2026, 1, 1), 1),),
        YieldConvention.STREET,
    )
    solution = batch.solve_yield(np.array([1e9]))

    assert not solution.converged[0]
    with pytest.raises(PricingError, match="rows: \\[0\\]"):
        solution.require_all()


def test_rejects_yield_at_or_below_negative_compounding_frequency() -> None:
    batch = BondBatch(
        (make_flows("domain", "0.05", date(2026, 1, 1), 1),),
        YieldConvention.STREET,
    )

    with pytest.raises(PricingError, match="greater than negative"):
        batch.dirty(-1.0)


def test_solver_flags_target_beyond_fixed_yield_bracket() -> None:
    batch = BondBatch(
        (make_flows("bracket", "0.05", date(2026, 1, 1), 1),),
        YieldConvention.STREET,
    )

    assert not batch.solve_yield(1e12).converged[0]
