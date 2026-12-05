"""Constant-elasticity demand estimation and derived pricing relationships."""

from __future__ import annotations

from dataclasses import dataclass
from math import exp, isfinite, log, sqrt
from typing import TypeAlias

import numpy as np
from numpy.typing import NDArray

from bondengine.errors import PricingError

FloatArray: TypeAlias = NDArray[np.float64]
DemandValue: TypeAlias = float | FloatArray
_NORMAL_95 = 1.959963984540054
_FIT_EPSILON = np.finfo(np.float64).eps


@dataclass(frozen=True, slots=True)
class DemandCurve:
    """Fitted relation ``quantity = exp(log_intercept) * price**epsilon``."""

    log_intercept: float
    epsilon: float
    standard_error: float
    ci_lower: float
    ci_upper: float
    r_squared: float

    @property
    def intercept(self) -> float:
        """Return the positive scale parameter in the demand equation."""
        try:
            result = exp(self.log_intercept)
        except OverflowError as exc:
            raise PricingError("Demand scale overflows floating-point range") from exc
        if not isfinite(result):
            raise PricingError("Demand scale is not finite")
        return result

    def quantity(self, price: float | FloatArray) -> DemandValue:
        """Estimate quantity at a positive finite price or price array."""
        prices = _positive_values(price, "price")
        with np.errstate(over="ignore", invalid="ignore"):
            result = np.exp(self.log_intercept + self.epsilon * np.log(prices))
        if not np.all(np.isfinite(result)):
            raise PricingError("Quantity calculation produced a non-finite result")
        return _return_scalar_or_array(result)

    def price_for_quantity(self, quantity: float | FloatArray) -> DemandValue:
        """Return the market-clearing price for a positive quantity."""
        if self.epsilon == 0:
            raise PricingError("Cannot invert a demand curve with zero elasticity")
        quantities = _positive_values(quantity, "quantity")
        with np.errstate(over="ignore", invalid="ignore"):
            result = np.exp(
                (np.log(quantities) - self.log_intercept) / self.epsilon
            )
        if not np.all(np.isfinite(result)) or np.any(result <= 0):
            raise PricingError("Inverse demand produced a non-finite or non-positive price")
        return _return_scalar_or_array(result)

    def proceeds_maximising_price(self) -> None:
        """Return no finite maximizer, or raise if all prices maximize proceeds.

        For constant-elasticity demand, proceeds are monotone in price unless
        epsilon is -1, when proceeds are constant for every positive price.
        No finite unique maximizing price exists in either case.
        """
        if self.epsilon == -1:
            raise PricingError(
                "Proceeds are constant at every price when elasticity is -1"
            )
        return None

    def arc_elasticity(self, price1: float, price2: float) -> float:
        """Calculate midpoint arc elasticity between two prices on this curve."""
        prices = _positive_values([price1, price2], "price")
        if prices[0] == prices[1]:
            raise PricingError("Arc elasticity requires distinct prices")
        quantities = np.asarray(self.quantity(prices), dtype=np.float64)
        delta_price = prices[1] - prices[0]
        delta_quantity = quantities[1] - quantities[0]
        mean_price = (prices[0] + prices[1]) / 2
        mean_quantity = (quantities[0] + quantities[1]) / 2
        result = (delta_quantity / mean_quantity) / (delta_price / mean_price)
        if not isfinite(float(result)):
            raise PricingError("Arc elasticity is not finite")
        return float(result)

    def yield_semi_elasticity(
        self,
        modified_duration: float | FloatArray,
        dirty: float | FloatArray,
        clean: float | FloatArray,
    ) -> DemandValue:
        """Compute ``d ln Q / dy = -epsilon * D_mod * dirty / clean``."""
        duration_values, dirty_values, clean_values = np.broadcast_arrays(
            _finite_values(modified_duration, "modified_duration"),
            _positive_values(dirty, "dirty"),
            _positive_values(clean, "clean"),
        )
        if np.any(duration_values < 0):
            raise PricingError("modified_duration must not be negative")
        result = (
            -self.epsilon
            * duration_values
            * dirty_values
            / clean_values
        )
        if not np.all(np.isfinite(result)):
            raise PricingError("Yield semi-elasticity is not finite")
        return _return_scalar_or_array(result)


def fit_constant_elasticity(
    prices: list[float] | tuple[float, ...] | FloatArray,
    quantities: list[float] | tuple[float, ...] | FloatArray,
) -> DemandCurve:
    """Fit log(quantity) on log(price) by ordinary least squares."""
    price_values = _positive_values(prices, "prices")
    quantity_values = _positive_values(quantities, "quantities")
    if price_values.ndim != 1 or quantity_values.ndim != 1:
        raise PricingError("prices and quantities must be one-dimensional")
    if price_values.size != quantity_values.size:
        raise PricingError("prices and quantities must have equal lengths")
    if price_values.size < 3:
        raise PricingError("At least three observations are required")

    log_prices = np.log(price_values)
    log_quantities = np.log(quantity_values)
    centered_prices = log_prices - np.mean(log_prices)
    centered_quantities = log_quantities - np.mean(log_quantities)
    sum_squares_x = float(np.dot(centered_prices, centered_prices))
    if sum_squares_x <= _FIT_EPSILON * max(1.0, float(np.dot(log_prices, log_prices))):
        raise PricingError("Prices must contain variation to estimate elasticity")

    epsilon = float(np.dot(centered_prices, centered_quantities) / sum_squares_x)
    log_intercept = float(np.mean(log_quantities) - epsilon * np.mean(log_prices))
    residuals = log_quantities - (log_intercept + epsilon * log_prices)
    residual_sum_squares = float(np.dot(residuals, residuals))
    total_sum_squares = float(np.dot(centered_quantities, centered_quantities))
    if residual_sum_squares <= (
        _FIT_EPSILON**2 * max(1.0, total_sum_squares)
    ):
        residual_sum_squares = 0.0
    standard_error = sqrt(
        residual_sum_squares / (price_values.size - 2) / sum_squares_x
    )
    if total_sum_squares == 0:
        r_squared = 1.0 if residual_sum_squares == 0 else 0.0
    else:
        r_squared = 1.0 - residual_sum_squares / total_sum_squares
    if not all(
        isfinite(value)
        for value in (log_intercept, epsilon, standard_error, r_squared)
    ):
        raise PricingError("Demand regression produced non-finite statistics")

    margin = _NORMAL_95 * standard_error
    return DemandCurve(
        log_intercept=log_intercept,
        epsilon=epsilon,
        standard_error=standard_error,
        ci_lower=epsilon - margin,
        ci_upper=epsilon + margin,
        r_squared=min(1.0, max(0.0, r_squared)),
    )


def _positive_values(value: object, field: str) -> FloatArray:
    result = _finite_values(value, field)
    if np.any(result <= 0):
        raise PricingError(f"{field} values must be positive")
    return result


def _finite_values(value: object, field: str) -> FloatArray:
    try:
        result = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError, OverflowError) as exc:
        raise PricingError(f"{field} must contain finite numeric values") from exc
    if not np.all(np.isfinite(result)):
        raise PricingError(f"{field} values must be finite")
    return result


def _return_scalar_or_array(value: FloatArray) -> DemandValue:
    if value.ndim == 0:
        return float(value)
    return np.asarray(value, dtype=np.float64)
