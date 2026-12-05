"""Exact day-count conventions used for bond accrual calculations."""

from __future__ import annotations

from datetime import date
from enum import Enum
from fractions import Fraction

from bondengine.errors import ScheduleError


class DayCount(Enum):
    """Supported bond day-count conventions."""

    THIRTY_360 = "30/360"
    THIRTY_E_360 = "30E/360"
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    ACT_ACT_ICMA = "ACT/ACT ICMA"

    @classmethod
    def parse(cls, value: DayCount | str) -> DayCount:
        """Parse a convention name or common alias."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ValueError(f"Unsupported day-count convention: {value!r}")

        normalized = value.strip().upper()
        for punctuation in ("_", "-", "(", ")"):
            normalized = normalized.replace(punctuation, " ")
        normalized = " ".join(normalized.split())
        aliases = {
            "30/360": cls.THIRTY_360,
            "30/360 ISDA": cls.THIRTY_360,
            "30/360 BOND BASIS": cls.THIRTY_360,
            "30/360 ISDA BOND BASIS": cls.THIRTY_360,
            "BOND BASIS": cls.THIRTY_360,
            "US 30/360": cls.THIRTY_360,
            "30/360 US": cls.THIRTY_360,
            "30E/360": cls.THIRTY_E_360,
            "30E/360 ISDA": cls.THIRTY_E_360,
            "EURO 30/360": cls.THIRTY_E_360,
            "ACT/360": cls.ACT_360,
            "ACTUAL/360": cls.ACT_360,
            "ACT/365F": cls.ACT_365F,
            "ACTUAL/365F": cls.ACT_365F,
            "ACT/365 FIXED": cls.ACT_365F,
            "ACTUAL/365 FIXED": cls.ACT_365F,
            "ACT/ACT ISDA": cls.ACT_ACT_ISDA,
            "ACTUAL/ACTUAL ISDA": cls.ACT_ACT_ISDA,
            "ACT/ACT ICMA": cls.ACT_ACT_ICMA,
            "ACTUAL/ACTUAL ICMA": cls.ACT_ACT_ICMA,
        }
        try:
            return aliases[normalized]
        except KeyError as exc:
            raise ValueError(f"Unsupported day-count convention: {value!r}") from exc


def year_fraction(
    dc: DayCount | str,
    d1: date,
    d2: date,
    ref_start: date | None = None,
    ref_end: date | None = None,
    freq: int | None = None,
) -> Fraction:
    """Return the exact year fraction between two dates."""
    convention = DayCount.parse(dc)
    if d2 < d1:
        raise ScheduleError("End date must not precede start date")

    if convention is DayCount.THIRTY_360:
        start_day = min(d1.day, 30)
        end_day = d2.day
        if start_day == 30 and end_day == 31:
            end_day = 30
        numerator = (
            360 * (d2.year - d1.year)
            + 30 * (d2.month - d1.month)
            + end_day
            - start_day
        )
        return Fraction(numerator, 360)

    if convention is DayCount.THIRTY_E_360:
        start_day = min(d1.day, 30)
        end_day = min(d2.day, 30)
        numerator = (
            360 * (d2.year - d1.year)
            + 30 * (d2.month - d1.month)
            + end_day
            - start_day
        )
        return Fraction(numerator, 360)

    actual_days = (d2 - d1).days
    if convention is DayCount.ACT_360:
        return Fraction(actual_days, 360)
    if convention is DayCount.ACT_365F:
        return Fraction(actual_days, 365)
    if convention is DayCount.ACT_ACT_ICMA:
        if ref_start is None or ref_end is None or freq is None:
            raise ScheduleError(
                "ACT/ACT ICMA requires ref_start, ref_end, and freq"
            )
        if ref_end <= ref_start:
            raise ScheduleError("ICMA reference period must have positive length")
        if freq <= 0 or 12 % freq != 0:
            raise ScheduleError("ICMA frequency must be a positive divisor of 12")
        if d1 < ref_start or d2 > ref_end:
            raise ScheduleError("Accrual dates must lie within the ICMA reference period")
        return Fraction(actual_days, (ref_end - ref_start).days * freq)

    total = Fraction()
    segment_start = d1
    while segment_start < d2:
        if segment_start.year == d2.year:
            segment_end = d2
        else:
            segment_end = date(segment_start.year + 1, 1, 1)
        year_length = 366 if _is_leap_year(segment_start.year) else 365
        total += Fraction((segment_end - segment_start).days, year_length)
        segment_start = segment_end
    return total


def _is_leap_year(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
