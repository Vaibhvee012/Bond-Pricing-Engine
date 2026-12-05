"""Validated annual-compounding zero curves with ACT/365 interpolation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite

from bondengine.errors import PricingError


@dataclass(frozen=True, slots=True)
class ZeroCurve:
    """Zero rates indexed by pillar dates, measured from ``valuation_date``.

    Rates use annual compounding and ACT/365 time. Rates are linearly
    interpolated between pillars and held flat beyond the outer pillars.
    """

    valuation_date: date
    dates: tuple[date, ...]
    zero_rates: tuple[float, ...]

    def __post_init__(self) -> None:
        _require_date(self.valuation_date, "valuation_date")
        try:
            dates = tuple(self.dates)
            rates = tuple(float(rate) for rate in self.zero_rates)
        except (TypeError, ValueError, OverflowError) as exc:
            raise PricingError("Curve dates and rates must be finite sequences") from exc
        if not dates:
            raise PricingError("ZeroCurve requires at least one pillar")
        if len(dates) != len(rates):
            raise PricingError("Curve dates and zero_rates must have equal lengths")
        previous = self.valuation_date
        for pillar in dates:
            _require_date(pillar, "curve pillar")
            if pillar <= previous:
                raise PricingError(
                    "Curve pillar dates must be strictly increasing and after valuation_date"
                )
            previous = pillar
        for rate in rates:
            if not isfinite(rate) or rate <= -1:
                raise PricingError("Annual-compounding zero rates must be finite and greater than -1")
        object.__setattr__(self, "dates", dates)
        object.__setattr__(self, "zero_rates", rates)

    def zero_rate(self, day: date) -> float:
        """Return the linearly interpolated annual zero rate at ``day``."""
        _require_date(day, "day")
        if day <= self.valuation_date:
            raise PricingError("Curve lookup date must be after valuation_date")
        if day <= self.dates[0]:
            return self.zero_rates[0]
        if day >= self.dates[-1]:
            return self.zero_rates[-1]

        for left_index, right_date in enumerate(self.dates[1:], start=1):
            if day <= right_date:
                left_date = self.dates[left_index - 1]
                left_rate = self.zero_rates[left_index - 1]
                right_rate = self.zero_rates[left_index]
                fraction = (day - left_date).days / (right_date - left_date).days
                return left_rate + fraction * (right_rate - left_rate)
        raise PricingError(f"Unable to interpolate zero rate for {day}")

    def discount_factor(self, day: date, spread: float = 0.0) -> float:
        """Return an annual-compounded discount factor for ``day``."""
        if not isfinite(spread):
            raise PricingError("Spread must be finite")
        time = (day - self.valuation_date).days / 365.0
        if time <= 0:
            raise PricingError("Discount date must be after valuation_date")
        base = 1.0 + self.zero_rate(day) + spread
        if not isfinite(base) or base <= 0:
            raise PricingError("Zero rate plus spread must produce a positive discount base")
        return base ** (-time)


def _require_date(value: object, field: str) -> None:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise PricingError(f"{field} must be a date")
