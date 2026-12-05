"""Vectorized float64 pricing and risk calculations for batches of bonds."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeAlias

import numpy as np
from numpy.typing import NDArray

from bondengine.conventions import YieldConvention
from bondengine.curve import ZeroCurve
from bondengine.errors import PricingError
from bondengine.schedule import SettledFlows

FloatArray: TypeAlias = NDArray[np.float64]
BoolArray: TypeAlias = NDArray[np.bool_]
_LOWER_YIELD = -0.5
_UPPER_YIELD = 10.0
_PRICE_TOLERANCE = 1e-12
_YIELD_TOLERANCE = 1e-12


@dataclass(frozen=True, slots=True)
class BatchRisk:
    """Analytical risk measures returned as one float64 value per row."""

    macaulay_duration: FloatArray
    modified_duration: FloatArray
    convexity: FloatArray
    dv01: FloatArray


@dataclass(frozen=True, slots=True)
class Solution:
    """Vector of solved yields and per-row convergence flags."""

    yields: FloatArray
    converged: BoolArray

    def require_all(self) -> FloatArray:
        """Return yields or raise when any row did not converge."""
        if not bool(np.all(self.converged)):
            failed = np.flatnonzero(~self.converged).tolist()
            raise PricingError(f"Yield solution did not converge for rows: {failed}")
        return self.yields


@dataclass(frozen=True, slots=True)
class BondBatch:
    """Padded batch cash flows with convention-specific discount exponents."""

    flows: tuple[SettledFlows, ...]
    convention: YieldConvention
    cashflows: FloatArray
    exponents: FloatArray
    accrued_interest: FloatArray
    compounding_frequency: FloatArray

    def __init__(
        self, flows: tuple[SettledFlows, ...] | list[SettledFlows], convention: YieldConvention
    ) -> None:
        rows = tuple(flows)
        if not rows:
            raise PricingError("BondBatch requires at least one SettledFlows row")
        if not isinstance(convention, YieldConvention):
            raise PricingError("convention must be a YieldConvention")
        if any(not isinstance(flow, SettledFlows) for flow in rows):
            raise PricingError("Every batch row must be SettledFlows")

        width = max((len(flow.cashflows) for flow in rows), default=0)
        amounts = np.zeros((len(rows), width), dtype=np.float64)
        exponents = np.zeros((len(rows), width), dtype=np.float64)
        accrued = np.empty(len(rows), dtype=np.float64)
        frequencies = np.empty(len(rows), dtype=np.float64)
        for row_index, flow in enumerate(rows):
            if len(flow.cashflows) != len(flow.n_street) or len(flow.cashflows) != len(
                flow.t_act365
            ):
                raise PricingError(f"Cash-flow timing mismatch in row {row_index}")
            frequency = flow.frequency if convention is YieldConvention.STREET else 1
            if (
                not isinstance(frequency, int)
                or isinstance(frequency, bool)
                or frequency not in {1, 2, 4, 12}
            ):
                raise PricingError(f"Invalid compounding frequency in row {row_index}")
            frequencies[row_index] = frequency
            accrued[row_index] = float(flow.accrued_interest)
            row_amounts = [float(period.total) for period in flow.cashflows]
            row_exponents = (
                flow.n_street
                if convention is YieldConvention.STREET
                else flow.t_act365
            )
            amounts[row_index, : len(row_amounts)] = row_amounts
            exponents[row_index, : len(row_exponents)] = [
                float(exponent) for exponent in row_exponents
            ]
        if (
            not np.all(np.isfinite(amounts))
            or not np.all(np.isfinite(exponents))
            or not np.all(np.isfinite(accrued))
            or np.any(amounts < 0)
            or np.any(exponents < 0)
        ):
            raise PricingError("Batch cash flows and timing exponents must be finite and non-negative")
        for name, value in (
            ("flows", rows),
            ("convention", convention),
            ("cashflows", amounts),
            ("exponents", exponents),
            ("accrued_interest", accrued),
            ("compounding_frequency", frequencies),
        ):
            object.__setattr__(self, name, value)

    @property
    def size(self) -> int:
        """Number of bond rows."""
        return self.cashflows.shape[0]

    def dirty(self, yield_rate: float | FloatArray) -> FloatArray:
        """Calculate dirty prices for scalar or per-row yields."""
        yields = _yield_vector(yield_rate, self.size)
        base = self._base(yields)
        discounts = np.power(base[:, None], -self.exponents)
        prices = np.sum(self.cashflows * discounts, axis=1, dtype=np.float64)
        if not np.all(np.isfinite(prices)):
            raise PricingError("Dirty price calculation produced a non-finite result")
        return prices

    def clean(self, yield_rate: float | FloatArray) -> FloatArray:
        """Calculate clean prices per 100 face."""
        prices = self.dirty(yield_rate) - self.accrued_interest
        if not np.all(np.isfinite(prices)):
            raise PricingError("Clean price calculation produced a non-finite result")
        return prices

    def risk(self, yield_rate: float | FloatArray) -> BatchRisk:
        """Calculate analytical Macaulay/modified duration, convexity, and DV01."""
        yields = _yield_vector(yield_rate, self.size)
        base = self._base(yields)
        discounts = np.power(base[:, None], -self.exponents)
        present_values = self.cashflows * discounts
        prices = np.sum(present_values, axis=1, dtype=np.float64)
        if np.any(prices <= 0) or not np.all(np.isfinite(prices)):
            raise PricingError("Risk metrics require positive finite dirty prices")
        period_years = self.exponents / self.compounding_frequency[:, None]
        macaulay = np.sum(present_values * period_years, axis=1) / prices
        modified = macaulay / base
        convexity = np.sum(
            present_values
            * self.exponents
            * (self.exponents + 1)
            / (
                self.compounding_frequency[:, None] ** 2
                * base[:, None] ** 2
            ),
            axis=1,
        ) / prices
        dv01 = prices * modified * 1e-4
        results = (macaulay, modified, convexity, dv01)
        if any(not np.all(np.isfinite(result)) for result in results):
            raise PricingError("Risk calculation produced a non-finite result")
        return BatchRisk(*results)

    def dirty_from_curve(
        self, curve: ZeroCurve, spread: float | FloatArray = 0.0
    ) -> FloatArray:
        """Price cash flows from a zero curve plus a per-row annual spread."""
        rates, times = self._curve_inputs(curve)
        spreads = _yield_vector(spread, self.size, field="spread")
        base = 1.0 + rates + spreads[:, None]
        if np.any(base <= 0) or not np.all(np.isfinite(base)):
            raise PricingError("Zero rates plus spread must produce positive discount bases")
        with np.errstate(over="ignore", invalid="ignore", under="ignore"):
            prices = np.sum(
                self.cashflows * np.power(base, -times),
                axis=1,
                dtype=np.float64,
            )
        if not np.all(np.isfinite(prices)):
            raise PricingError("Curve pricing produced a non-finite result")
        return prices

    def z_spread(
        self,
        curve: ZeroCurve,
        clean: float | FloatArray,
        *,
        max_iterations: int = 128,
        price_tolerance: float = _PRICE_TOLERANCE,
        spread_tolerance: float = _YIELD_TOLERANCE,
    ) -> Solution:
        """Solve per-row constant annual z-spreads for observed clean prices."""
        if (
            not isinstance(max_iterations, int)
            or isinstance(max_iterations, bool)
            or max_iterations <= 0
        ):
            raise PricingError("max_iterations must be a positive integer")
        if (
            not np.isfinite(price_tolerance)
            or not np.isfinite(spread_tolerance)
            or price_tolerance <= 0
            or spread_tolerance <= 0
        ):
            raise PricingError("Solver tolerances must be finite and positive")

        rates, times = self._curve_inputs(curve)
        targets = _yield_vector(clean, self.size, field="clean")
        targets = targets + self.accrued_interest
        low = np.full(self.size, _LOWER_YIELD, dtype=np.float64)
        high = np.full(self.size, _UPPER_YIELD, dtype=np.float64)
        low_prices, low_valid = self._curve_price_at(rates, times, low)
        high_prices, high_valid = self._curve_price_at(rates, times, high)
        valid = (
            (targets > 0)
            & low_valid
            & high_valid
            & (targets <= low_prices)
            & (targets >= high_prices)
        )
        current = (low + high) / 2
        spreads = np.zeros(self.size, dtype=np.float64)
        converged = np.zeros(self.size, dtype=np.bool_)

        for _ in range(max_iterations):
            active = valid & ~converged
            if not np.any(active):
                break
            prices, price_valid = self._curve_price_at(rates, times, current)
            valid &= price_valid
            residual = prices - targets
            newly_converged = active & (np.abs(residual) <= price_tolerance)
            spreads[newly_converged] = current[newly_converged]
            converged |= newly_converged

            moving = active & ~newly_converged
            lower_update = moving & (residual > 0)
            upper_update = moving & (residual < 0)
            low[lower_update] = current[lower_update]
            high[upper_update] = current[upper_update]

            derivative = self._curve_price_derivative(rates, times, current)
            with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                newton = current - residual / derivative
            midpoint = (low + high) / 2
            safe_newton = (
                np.isfinite(newton)
                & (newton > low)
                & (newton < high)
                & (np.abs(derivative) > np.finfo(np.float64).tiny)
            )
            candidate = np.where(safe_newton, newton, midpoint)
            narrow = moving & ((high - low) <= spread_tolerance)
            spreads[narrow] = midpoint[narrow]
            converged |= narrow
            still_moving = moving & ~narrow
            current[still_moving] = candidate[still_moving]

        return Solution(spreads, converged)

    def solve_yield(
        self,
        target_price: float | FloatArray,
        *,
        clean: bool = False,
        max_iterations: int = 128,
        price_tolerance: float = _PRICE_TOLERANCE,
        yield_tolerance: float = _YIELD_TOLERANCE,
    ) -> Solution:
        """Solve each row's yield by safeguarded vectorized Newton/bisection."""
        if (
            not isinstance(max_iterations, int)
            or isinstance(max_iterations, bool)
            or max_iterations <= 0
        ):
            raise PricingError("max_iterations must be a positive integer")
        if (
            not np.isfinite(price_tolerance)
            or not np.isfinite(yield_tolerance)
            or price_tolerance <= 0
            or yield_tolerance <= 0
        ):
            raise PricingError("Solver tolerances must be finite and positive")

        targets = _yield_vector(target_price, self.size, field="target_price")
        if clean:
            targets = targets + self.accrued_interest
        valid = targets > 0
        low = np.full(self.size, _LOWER_YIELD, dtype=np.float64)
        high = np.full(self.size, _UPPER_YIELD, dtype=np.float64)
        low_price, low_valid = self._price_at(low)
        high_price, high_valid = self._price_at(high)
        valid &= low_valid & high_valid & (targets <= low_price) & (targets >= high_price)

        current = (low + high) / 2
        converged = np.zeros(self.size, dtype=np.bool_)
        yields = np.zeros(self.size, dtype=np.float64)
        for _ in range(max_iterations):
            active = valid & ~converged
            if not np.any(active):
                break
            price, row_valid = self._price_at(current)
            valid &= row_valid
            residual = price - targets
            newly_converged = active & (np.abs(residual) <= price_tolerance)
            yields[newly_converged] = current[newly_converged]
            converged |= newly_converged

            moving = active & ~newly_converged
            lower_update = moving & (residual > 0)
            upper_update = moving & (residual < 0)
            low[lower_update] = current[lower_update]
            high[upper_update] = current[upper_update]

            derivative = self._price_derivative(current)
            with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                newton = current - residual / derivative
            midpoint = (low + high) / 2
            safe_newton = (
                np.isfinite(newton)
                & (newton > low)
                & (newton < high)
                & (np.abs(derivative) > np.finfo(np.float64).tiny)
            )
            candidate = np.where(safe_newton, newton, midpoint)
            narrow = moving & ((high - low) <= yield_tolerance)
            yields[narrow] = midpoint[narrow]
            converged |= narrow
            still_moving = moving & ~narrow
            current[still_moving] = candidate[still_moving]

        return Solution(yields, converged)

    def _base(self, yields: FloatArray) -> FloatArray:
        base = 1 + yields / self.compounding_frequency
        if np.any(yields <= -self.compounding_frequency):
            raise PricingError("Yield must be greater than negative compounding frequency")
        if not np.all(np.isfinite(base)) or np.any(base <= 0):
            raise PricingError("Yield produced a non-positive or non-finite discount base")
        return base

    def _price_at(self, yields: FloatArray) -> tuple[FloatArray, BoolArray]:
        base = 1 + yields / self.compounding_frequency
        valid = (
            np.isfinite(base)
            & (base > 0)
            & (yields > -self.compounding_frequency)
        )
        prices = np.zeros(self.size, dtype=np.float64)
        if np.any(valid):
            with np.errstate(over="ignore", invalid="ignore", under="ignore"):
                values = np.sum(
                    self.cashflows[valid]
                    * np.power(base[valid, None], -self.exponents[valid]),
                    axis=1,
                )
            finite = np.isfinite(values)
            valid_indices = np.flatnonzero(valid)
            prices[valid_indices[finite]] = values[finite]
            valid[valid_indices[~finite]] = False
        return prices, valid

    def _price_derivative(self, yields: FloatArray) -> FloatArray:
        base = 1 + yields / self.compounding_frequency
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            derivative = -np.sum(
                self.cashflows
                * (
                    self.exponents
                    / self.compounding_frequency[:, None]
                )
                * np.power(base[:, None], -self.exponents - 1),
                axis=1,
            )
        return derivative

    def _curve_inputs(self, curve: ZeroCurve) -> tuple[FloatArray, FloatArray]:
        if not isinstance(curve, ZeroCurve):
            raise PricingError("curve must be a ZeroCurve")
        rates = np.zeros_like(self.cashflows)
        times = np.zeros_like(self.exponents)
        for row_index, flow in enumerate(self.flows):
            if flow.settlement_date != curve.valuation_date:
                raise PricingError(
                    f"Curve valuation_date must match settlement date for row {row_index}"
                )
            for column, period in enumerate(flow.cashflows):
                rates[row_index, column] = curve.zero_rate(period.pay_date)
                times[row_index, column] = (
                    period.pay_date - curve.valuation_date
                ).days / 365.0
        return rates, times

    def _curve_price_at(
        self, rates: FloatArray, times: FloatArray, spreads: FloatArray
    ) -> tuple[FloatArray, BoolArray]:
        base = 1.0 + rates + spreads[:, None]
        valid = np.all(np.isfinite(base) & (base > 0), axis=1)
        prices = np.zeros(self.size, dtype=np.float64)
        if np.any(valid):
            with np.errstate(over="ignore", invalid="ignore", under="ignore"):
                values = np.sum(
                    self.cashflows[valid]
                    * np.power(base[valid], -times[valid]),
                    axis=1,
                )
            finite = np.isfinite(values)
            valid_indices = np.flatnonzero(valid)
            prices[valid_indices[finite]] = values[finite]
            valid[valid_indices[~finite]] = False
        return prices, valid

    def _curve_price_derivative(
        self, rates: FloatArray, times: FloatArray, spreads: FloatArray
    ) -> FloatArray:
        base = 1.0 + rates + spreads[:, None]
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            return -np.sum(
                self.cashflows
                * times
                * np.power(base, -times - 1.0),
                axis=1,
            )


def _yield_vector(
    values: float | FloatArray, size: int, *, field: str = "yield_rate"
) -> FloatArray:
    try:
        vector = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError, OverflowError) as exc:
        raise PricingError(f"{field} must be a finite numeric scalar or vector") from exc
    if vector.ndim == 0:
        vector = np.full(size, float(vector), dtype=np.float64)
    elif vector.ndim != 1 or vector.shape[0] != size:
        raise PricingError(f"{field} must be scalar or contain one value per batch row")
    else:
        vector = vector.copy()
    if not np.all(np.isfinite(vector)):
        raise PricingError(f"{field} values must be finite")
    return vector
