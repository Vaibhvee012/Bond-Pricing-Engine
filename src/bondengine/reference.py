"""Sixty-digit Decimal reference pricing, yield, and risk calculations."""

from __future__ import annotations

from decimal import (
    Decimal,
    InvalidOperation,
    ROUND_HALF_UP,
    localcontext,
)
from dataclasses import dataclass
from fractions import Fraction
from typing import TypeAlias

from bondengine.conventions import YieldConvention
from bondengine.errors import PricingError
from bondengine.schedule import SettledFlows

DecimalInput: TypeAlias = Decimal | Fraction | int | float
REFERENCE_PRECISION = 60
_ZERO = Decimal(0)
_ONE = Decimal(1)
_BP = Decimal("0.0001")


@dataclass(frozen=True, slots=True)
class RiskMetrics:
    """Immutable risk metrics: Macaulay duration, modified duration, convexity, DV01."""

    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    dv01: Decimal


def dirty_price(
    flows: SettledFlows,
    yield_rate: DecimalInput,
    frequency: int,
    convention: YieldConvention = YieldConvention.STREET,
) -> Decimal:
    """Discount future cash flows using the selected yield convention."""
    with localcontext() as context:
        context.prec = REFERENCE_PRECISION
        y = _decimal(yield_rate, "yield_rate")
        exponent_data = _pricing_data(flows, frequency, convention, y)
        return _price_from_data(exponent_data, y, convention.compounding_frequency(frequency))


def clean_price(
    flows: SettledFlows,
    yield_rate: DecimalInput,
    frequency: int,
    convention: YieldConvention = YieldConvention.STREET,
) -> Decimal:
    """Return dirty price less accrued interest, per 100 face."""
    with localcontext() as context:
        context.prec = REFERENCE_PRECISION
        _require_flows(flows)
        return dirty_price(flows, yield_rate, frequency, convention) - _fraction_decimal(
            flows.accrued_interest
        )


def solve_yield(
    flows: SettledFlows,
    target_price: DecimalInput,
    frequency: int,
    convention: YieldConvention = YieldConvention.STREET,
    *,
    clean: bool = False,
    x0: DecimalInput | None = None,
    tolerance: DecimalInput = Decimal("1e-40"),
) -> Decimal:
    """Solve yield by bisection, optionally accepting improving Newton steps.

    ``target_price`` is dirty unless ``clean=True``, in which case accrued
    interest is added before solving.
    """
    with localcontext() as context:
        context.prec = REFERENCE_PRECISION
        _require_flows(flows)
        target = _decimal(target_price, "target_price")
        if target <= 0:
            raise PricingError("target_price must be positive")
        if clean:
            target += _fraction_decimal(flows.accrued_interest)
        tol = _decimal(tolerance, "tolerance")
        if tol <= 0:
            raise PricingError("tolerance must be positive")

        m = convention.compounding_frequency(frequency)
        data = _pricing_data(flows, frequency, convention, Decimal(0))
        if not any(amount > 0 and exponent > 0 for amount, exponent in data):
            raise PricingError("Cash flows must include a positive future amount")

        low = Decimal(-m) + Decimal("1e-50")
        high = _ONE
        low_price = _price_from_data(data, low, m)
        if low_price < target:
            raise PricingError("No yield solution: target exceeds price at yield boundary")
        high_price = _price_from_data(data, high, m)
        expansions = 0
        while high_price > target and expansions < 256:
            high = high * 2 + _ONE
            high_price = _price_from_data(data, high, m)
            expansions += 1
        if high_price > target:
            raise PricingError("Unable to bracket yield solution")

        for _ in range(512):
            midpoint = (low + high) / 2
            midpoint_price = _price_from_data(data, midpoint, m)
            residual = midpoint_price - target
            if abs(residual) <= tol or high - low <= tol:
                low = high = midpoint
                break
            if residual > 0:
                low = midpoint
            else:
                high = midpoint
        else:
            raise PricingError("Yield bisection did not converge")

        best_yield = (low + high) / 2
        best_residual = abs(_price_from_data(data, best_yield, m) - target)
        if x0 is not None:
            candidate = _decimal(x0, "x0")
            for _ in range(32):
                if candidate <= -m:
                    break
                candidate_price = _price_from_data(data, candidate, m)
                candidate_residual = abs(candidate_price - target)
                if candidate_residual < best_residual:
                    best_yield, best_residual = candidate, candidate_residual
                derivative = _price_derivative(data, candidate, m)
                if derivative == 0:
                    break
                next_candidate = candidate - (candidate_price - target) / derivative
                if next_candidate <= -m:
                    break
                if abs(next_candidate - candidate) <= tol:
                    candidate = next_candidate
                    continue
                candidate = next_candidate
        return +best_yield


def risk(
    flows: SettledFlows,
    yield_rate: DecimalInput,
    frequency: int,
    convention: YieldConvention = YieldConvention.STREET,
) -> RiskMetrics:
    """Calculate Macaulay duration, modified duration, convexity, and DV01."""
    with localcontext() as context:
        context.prec = REFERENCE_PRECISION
        y = _decimal(yield_rate, "yield_rate")
        m = convention.compounding_frequency(frequency)
        data = _pricing_data(flows, frequency, convention, y)
        price = _price_from_data(data, y, m)
        if price <= 0:
            raise PricingError("Risk metrics require a positive dirty price")
        base = _ONE + y / m
        weighted_periods = _ZERO
        convexity_numerator = _ZERO
        for amount, exponent in data:
            pv = amount * base ** (-exponent)
            weighted_periods += pv * exponent / m
            convexity_numerator += (
                pv * exponent * (exponent + 1) / (m * m * base * base)
            )
        macaulay = weighted_periods / price
        modified = macaulay / base
        convexity = convexity_numerator / price
        dv01 = price * modified * _BP
        return RiskMetrics(+macaulay, +modified, +convexity, +dv01)


def round_quote(value: DecimalInput, places: int = 4) -> Decimal:
    """Round a quote with decimal ROUND_HALF_UP semantics."""
    if not isinstance(places, int) or isinstance(places, bool) or places < 0:
        raise PricingError("places must be a non-negative integer")
    if isinstance(value, bool):
        raise PricingError("Quote must be a finite numeric value")
    try:
        if isinstance(value, Decimal):
            decimal_value = value
        elif isinstance(value, Fraction):
            with localcontext() as context:
                context.prec = REFERENCE_PRECISION
                decimal_value = _fraction_decimal(value)
        elif isinstance(value, int) and not isinstance(value, bool):
            decimal_value = Decimal(value)
        else:
            decimal_value = Decimal(repr(float(value)))
    except (ValueError, TypeError, InvalidOperation, OverflowError) as exc:
        raise PricingError(f"Quote must be a finite numeric value: {value!r}") from exc
    if not decimal_value.is_finite():
        raise PricingError("Quote must be finite")
    quantum = Decimal(1).scaleb(-places)
    try:
        with localcontext() as context:
            context.prec = REFERENCE_PRECISION
            return decimal_value.quantize(quantum, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise PricingError("Quote cannot be represented at the requested precision") from exc


def _pricing_data(
    flows: SettledFlows,
    frequency: int,
    convention: YieldConvention,
    yield_rate: Decimal,
) -> tuple[tuple[Decimal, Decimal], ...]:
    _require_flows(flows)
    if not isinstance(convention, YieldConvention):
        raise PricingError("convention must be a YieldConvention")
    m = convention.compounding_frequency(frequency)
    exponents = convention.exponents(flows)
    if len(exponents) != len(flows.cashflows):
        raise PricingError("Cash flows and timing exponents have different lengths")
    if _ONE + yield_rate / m <= 0:
        raise PricingError("yield_rate must be greater than negative compounding frequency")
    data: list[tuple[Decimal, Decimal]] = []
    for period, exponent in zip(flows.cashflows, exponents, strict=True):
        amount_fraction = period.total
        if amount_fraction < 0:
            raise PricingError("Negative cash flows are not supported by the reference engine")
        exponent_decimal = _fraction_decimal(exponent)
        if exponent_decimal < 0:
            raise PricingError("Cash-flow exponents must not be negative")
        data.append((_fraction_decimal(amount_fraction), exponent_decimal))
    return tuple(data)


def _price_from_data(
    data: tuple[tuple[Decimal, Decimal], ...], yield_rate: Decimal, m: int
) -> Decimal:
    base = _ONE + yield_rate / m
    if base <= 0:
        raise PricingError("yield_rate must be greater than negative compounding frequency")
    price = _ZERO
    for amount, exponent in data:
        price += amount * base ** (-exponent)
    return +price


def _price_derivative(
    data: tuple[tuple[Decimal, Decimal], ...], yield_rate: Decimal, m: int
) -> Decimal:
    base = _ONE + yield_rate / m
    if base <= 0:
        raise PricingError("yield_rate must be greater than negative compounding frequency")
    derivative = _ZERO
    for amount, exponent in data:
        derivative -= amount * exponent / m * base ** (-exponent - 1)
    return derivative


def _fraction_decimal(value: Fraction) -> Decimal:
    return Decimal(value.numerator) / Decimal(value.denominator)


def _decimal(value: DecimalInput, field: str) -> Decimal:
    try:
        if isinstance(value, Decimal):
            result = value
        elif isinstance(value, bool):
            raise TypeError
        elif isinstance(value, Fraction):
            result = _fraction_decimal(value)
        elif isinstance(value, int) and not isinstance(value, bool):
            result = Decimal(value)
        else:
            result = Decimal(repr(float(value)))
    except (ValueError, TypeError, InvalidOperation, OverflowError) as exc:
        raise PricingError(f"{field} must be a finite numeric value") from exc
    if not result.is_finite():
        raise PricingError(f"{field} must be finite")
    return result


def _require_flows(flows: SettledFlows) -> None:
    if not isinstance(flows, SettledFlows):
        raise PricingError("flows must be a SettledFlows instance")
