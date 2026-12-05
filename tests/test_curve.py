"""Tests for zero curve validation and interpolation."""

from datetime import date

import pytest

from bondengine.curve import ZeroCurve
from bondengine.errors import PricingError


def test_zero_curve_linearly_interpolates_act365_pillars() -> None:
    curve = ZeroCurve(
        valuation_date=date(2024, 1, 1),
        dates=(date(2025, 1, 1), date(2026, 1, 1)),
        zero_rates=(0.02, 0.04),
    )

    assert curve.zero_rate(date(2025, 1, 1)) == 0.02
    assert curve.zero_rate(date(2025, 7, 2)) == pytest.approx(
        0.02 + (182 / 365) * 0.02
    )


def test_zero_curve_uses_flat_extrapolation() -> None:
    curve = ZeroCurve(
        valuation_date=date(2024, 1, 1),
        dates=(date(2025, 1, 1), date(2026, 1, 1)),
        zero_rates=(0.02, 0.04),
    )

    assert curve.zero_rate(date(2024, 6, 1)) == 0.02
    assert curve.zero_rate(date(2027, 1, 1)) == 0.04


@pytest.mark.parametrize(
    ("dates", "rates"),
    [
        ((), ()),
        ((date(2025, 1, 1),), (0.02, 0.03)),
        ((date(2025, 1, 1), date(2025, 1, 1)), (0.02, 0.03)),
        ((date(2023, 12, 31),), (0.02,)),
        ((date(2025, 1, 1),), (float("nan"),)),
        ((date(2025, 1, 1),), (-1.0,)),
    ],
)
def test_rejects_invalid_curve_pillars_and_rates(
    dates: tuple[date, ...], rates: tuple[float, ...]
) -> None:
    with pytest.raises(PricingError):
        ZeroCurve(date(2024, 1, 1), dates, rates)


def test_rejects_curve_lookup_at_or_before_valuation_date() -> None:
    curve = ZeroCurve(date(2024, 1, 1), (date(2025, 1, 1),), (0.03,))

    with pytest.raises(PricingError, match="after valuation_date"):
        curve.zero_rate(date(2024, 1, 1))


def test_rejects_non_positive_discount_base() -> None:
    curve = ZeroCurve(date(2024, 1, 1), (date(2025, 1, 1),), (0.03,))

    with pytest.raises(PricingError, match="positive discount base"):
        curve.discount_factor(date(2025, 1, 1), spread=-1.03)
