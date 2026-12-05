"""Tests for curve-based vectorized pricing and z-spread."""

from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from bondengine.batch import BondBatch
from bondengine.conventions import YieldConvention
from bondengine.curve import ZeroCurve
from bondengine.daycount import DayCount
from bondengine.errors import PricingError
from bondengine.schedule import Bond, settled_flows


def make_flows(identifier: str, coupon: str, maturity: date, settle: date):
    bond = Bond(
        id=identifier,
        coupon_rate=Decimal(coupon),
        issue_date=date(2024, 1, 1),
        maturity=maturity,
        frequency=2,
        day_count=DayCount.ACT_ACT_ICMA,
    )
    return settled_flows(bond, settle)


def flat_curve(valuation_date: date, rate: float = 0.04) -> ZeroCurve:
    return ZeroCurve(
        valuation_date,
        (date(2035, 1, 1),),
        (rate,),
    )


def test_flat_curve_matches_xirr_pricing() -> None:
    settle = date(2024, 1, 1)
    flows = (
        make_flows("one", "0.05", date(2027, 1, 1), settle),
        make_flows("two", "0.03", date(2026, 1, 1), settle),
    )
    curve = flat_curve(settle, 0.04)
    curve_batch = BondBatch(flows, YieldConvention.STREET)
    xirr_batch = BondBatch(flows, YieldConvention.XIRR)

    np.testing.assert_allclose(
        curve_batch.dirty_from_curve(curve),
        xirr_batch.dirty(0.04),
        rtol=2e-15,
        atol=2e-14,
    )


def test_z_spread_recovers_known_spread_from_clean_price() -> None:
    settle = date(2024, 4, 1)
    flows = (
        make_flows("one", "0.06", date(2027, 1, 1), settle),
        make_flows("two", "0.03", date(2026, 1, 1), settle),
    )
    batch = BondBatch(flows, YieldConvention.STREET)
    curve = flat_curve(settle, 0.035)
    known_spreads = np.array([0.0125, -0.005])
    dirty_prices = batch.dirty_from_curve(curve, known_spreads)
    clean_prices = dirty_prices - batch.accrued_interest

    solution = batch.z_spread(curve, clean_prices)

    assert solution.converged.all()
    np.testing.assert_allclose(solution.require_all(), known_spreads, atol=2e-11, rtol=0)


def test_curve_valuation_date_must_match_each_settlement() -> None:
    settle = date(2024, 1, 1)
    batch = BondBatch(
        (make_flows("mismatch", "0.05", date(2026, 1, 1), settle),),
        YieldConvention.XIRR,
    )

    with pytest.raises(PricingError, match="match settlement date"):
        batch.dirty_from_curve(flat_curve(date(2024, 1, 2)))


def test_z_spread_flags_target_outside_solver_bracket() -> None:
    settle = date(2024, 1, 1)
    batch = BondBatch(
        (make_flows("unreachable", "0.05", date(2026, 1, 1), settle),),
        YieldConvention.STREET,
    )

    solution = batch.z_spread(flat_curve(settle), np.array([1e9]))

    assert not solution.converged[0]
    with pytest.raises(PricingError, match="rows"):
        solution.require_all()
