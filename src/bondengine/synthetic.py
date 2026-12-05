"""Seeded synthetic term-sheet generation for demos and benchmarks."""

from __future__ import annotations

import random
from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal

from bondengine.calendar import BusinessDayConvention, Calendar
from bondengine.daycount import DayCount
from bondengine.schedule import Bond

_FREQUENCIES = (1, 1, 1, 2, 2, 2, 4, 4, 12)
_DAY_COUNTS = tuple(DayCount)


def generate_bonds(
    count: int,
    *,
    seed: int = 0,
    issue_date: date = date(2018, 1, 1),
    settlement_date: date = date(2024, 1, 1),
    maturity_years: tuple[int, int] = (2, 20),
) -> tuple[Bond, ...]:
    """Generate reproducible random bond terms valid at ``settlement_date``."""
    if not isinstance(count, int) or isinstance(count, bool) or count <= 0:
        raise ValueError("count must be a positive integer")
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed must be an integer")
    if not isinstance(issue_date, date) or isinstance(issue_date, datetime):
        raise ValueError("issue_date must be a date")
    if not isinstance(settlement_date, date) or isinstance(settlement_date, datetime):
        raise ValueError("settlement_date must be a date")
    if issue_date >= settlement_date:
        raise ValueError("issue_date must precede settlement_date")
    if (
        not isinstance(maturity_years, tuple)
        or len(maturity_years) != 2
        or any(
            not isinstance(year, int) or isinstance(year, bool) or year <= 0
            for year in maturity_years
        )
        or maturity_years[0] > maturity_years[1]
    ):
        raise ValueError("maturity_years must be an increasing pair of positive integers")

    rng = random.Random(seed)
    bonds: list[Bond] = []
    for index in range(count):
        frequency = rng.choice(_FREQUENCIES)
        years_to_maturity = rng.randint(*maturity_years)
        maturity_month = rng.randint(1, 12)
        maturity_day = rng.randint(1, monthrange(
            settlement_date.year + years_to_maturity, maturity_month
        )[1])
        maturity = date(
            settlement_date.year + years_to_maturity,
            maturity_month,
            maturity_day,
        )
        coupon_percent = rng.randint(0, 1000)
        pay_adjust = rng.choice(
            (
                BusinessDayConvention.NONE,
                BusinessDayConvention.FOLLOWING,
                BusinessDayConvention.MODIFIED_FOLLOWING,
            )
        )
        holidays = frozenset(
            date(settlement_date.year + year_offset, 1, 1)
            for year_offset in range(1, min(years_to_maturity, 5))
            if rng.random() < 0.2
        )
        bonds.append(
            Bond(
                id=f"SYN-{seed:08d}-{index:08d}",
                coupon_rate=Decimal(coupon_percent) / Decimal(10000),
                issue_date=issue_date,
                maturity=maturity,
                frequency=frequency,
                day_count=rng.choice(_DAY_COUNTS),
                eom=rng.choice((False, True)),
                pay_adjust=pay_adjust,
                calendar=Calendar(holidays),
            )
        )
    return tuple(bonds)
