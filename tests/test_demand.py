"""Tests for constant-elasticity demand estimation."""

import numpy as np
import pytest

from bondengine.demand import DemandCurve, fit_constant_elasticity
from bondengine.errors import PricingError


def test_noise_free_fit_recovers_demand_parameters() -> None:
    prices = np.geomspace(2.0, 100.0, 30)
    expected_epsilon = -1.7
    expected_intercept = 4.2
    quantities = np.exp(expected_intercept) * prices**expected_epsilon

    curve = fit_constant_elasticity(prices, quantities)

    assert curve.epsilon == pytest.approx(expected_epsilon, abs=1e-14)
    assert curve.log_intercept == pytest.approx(expected_intercept, abs=1e-14)
    assert curve.standard_error < 1e-14
    assert curve.ci_lower <= expected_epsilon <= curve.ci_upper
    assert curve.r_squared == pytest.approx(1.0)


def test_seeded_simulation_has_reasonable_95_percent_ci_coverage() -> None:
    rng = np.random.default_rng(20261205)
    prices = np.geomspace(10.0, 200.0, 80)
    true_epsilon = -1.35
    log_intercept = 6.0
    covered = 0
    repetitions = 240

    for _ in range(repetitions):
        log_quantities = (
            log_intercept
            + true_epsilon * np.log(prices)
            + rng.normal(0.0, 0.12, size=prices.size)
        )
        curve = fit_constant_elasticity(prices, np.exp(log_quantities))
        covered += curve.ci_lower <= true_epsilon <= curve.ci_upper

    coverage = covered / repetitions
    assert 0.88 <= coverage <= 0.99


def test_quantity_and_inverse_demand_round_trip() -> None:
    curve = DemandCurve(
        log_intercept=np.log(500.0),
        epsilon=-1.4,
        standard_error=0.1,
        ci_lower=-1.6,
        ci_upper=-1.2,
        r_squared=0.95,
    )
    prices = np.array([10.0, 25.0, 80.0])

    quantities = curve.quantity(prices)
    recovered_prices = curve.price_for_quantity(quantities)

    np.testing.assert_allclose(recovered_prices, prices, rtol=2e-15, atol=0)


def test_arc_elasticity_converges_to_point_elasticity_for_close_prices() -> None:
    curve = DemandCurve(
        log_intercept=2.0,
        epsilon=-1.3,
        standard_error=0.1,
        ci_lower=-1.5,
        ci_upper=-1.1,
        r_squared=0.9,
    )

    assert curve.arc_elasticity(99.999, 100.001) == pytest.approx(-1.3, rel=1e-8)


def test_proceeds_maximizer_reports_no_finite_unique_price() -> None:
    curve = DemandCurve(
        log_intercept=2.0,
        epsilon=-1.3,
        standard_error=0.1,
        ci_lower=-1.5,
        ci_upper=-1.1,
        r_squared=0.9,
    )

    assert curve.proceeds_maximising_price() is None


def test_proceeds_are_constant_when_elasticity_is_minus_one() -> None:
    curve = DemandCurve(
        log_intercept=2.0,
        epsilon=-1.0,
        standard_error=0.1,
        ci_lower=-1.2,
        ci_upper=-0.8,
        r_squared=0.9,
    )

    with pytest.raises(PricingError, match="constant at every price"):
        curve.proceeds_maximising_price()


def test_yield_semi_elasticity_matches_finite_difference() -> None:
    curve = DemandCurve(
        log_intercept=3.0,
        epsilon=-1.6,
        standard_error=0.1,
        ci_lower=-1.8,
        ci_upper=-1.4,
        r_squared=0.95,
    )
    yield_rate = 0.04
    dirty_price = 102.5
    accrued_interest = 1.25
    modified_duration = 2.8
    clean_price = dirty_price - accrued_interest
    step = 1e-6

    def log_quantity_at(yield_value: float) -> float:
        dirty = dirty_price * np.exp(-modified_duration * (yield_value - yield_rate))
        clean = dirty - accrued_interest
        return float(np.log(curve.quantity(clean)))

    finite_difference = (
        log_quantity_at(yield_rate + step) - log_quantity_at(yield_rate - step)
    ) / (2 * step)
    analytic = curve.yield_semi_elasticity(
        modified_duration, dirty_price, clean_price
    )

    assert analytic == pytest.approx(finite_difference, rel=2e-8)


@pytest.mark.parametrize(
    ("prices", "quantities"),
    [
        ([1.0, 2.0], [3.0, 4.0]),
        ([1.0, 1.0, 1.0], [3.0, 4.0, 5.0]),
        ([1.0, 2.0, 3.0], [3.0, 0.0, 5.0]),
        ([1.0, float("nan"), 3.0], [3.0, 4.0, 5.0]),
        ([1.0, 2.0, 3.0], [3.0, 4.0]),
    ],
)
def test_fit_rejects_bad_inputs(
    prices: list[float], quantities: list[float]
) -> None:
    with pytest.raises(PricingError):
        fit_constant_elasticity(prices, quantities)


def test_demand_methods_reject_invalid_values() -> None:
    curve = DemandCurve(
        log_intercept=2.0,
        epsilon=-1.3,
        standard_error=0.1,
        ci_lower=-1.5,
        ci_upper=-1.1,
        r_squared=0.9,
    )

    with pytest.raises(PricingError, match="positive"):
        curve.quantity(0)
    with pytest.raises(PricingError, match="finite"):
        curve.price_for_quantity(float("inf"))
    with pytest.raises(PricingError, match="distinct"):
        curve.arc_elasticity(10, 10)
    with pytest.raises(PricingError, match="negative"):
        curve.yield_semi_elasticity(-1, 100, 99)
