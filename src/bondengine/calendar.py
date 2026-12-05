"""Business-day calendars and date-adjustment conventions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum

from bondengine.errors import ScheduleError


@dataclass(frozen=True, slots=True)
class Calendar:
    """A calendar defined by holidays and weekend weekdays.

    Weekdays use ``date.weekday()`` numbering: Monday is 0 and Sunday is 6.
    """

    holidays: frozenset[date] = frozenset()
    weekend: frozenset[int] = frozenset({5, 6})

    def __post_init__(self) -> None:
        holidays = frozenset(self.holidays)
        weekend = frozenset(self.weekend)
        if any(not isinstance(holiday, date) for holiday in holidays):
            raise TypeError("Calendar holidays must be date instances")
        if any(
            not isinstance(day, int) or isinstance(day, bool) or not 0 <= day <= 6
            for day in weekend
        ):
            raise ValueError("Weekend weekdays must be integers from 0 to 6")
        object.__setattr__(self, "holidays", holidays)
        object.__setattr__(self, "weekend", weekend)

    def is_business_day(self, day: date) -> bool:
        """Return whether ``day`` is neither a holiday nor a weekend day."""
        return day.weekday() not in self.weekend and day not in self.holidays


class BusinessDayConvention(Enum):
    """Rules for adjusting a date that is not a business day."""

    NONE = "none"
    FOLLOWING = "following"
    MODIFIED_FOLLOWING = "modified_following"
    PRECEDING = "preceding"

    def adjust(self, day: date, calendar: Calendar) -> date:
        """Adjust ``day`` according to this convention and ``calendar``."""
        if not isinstance(day, date):
            raise TypeError("day must be a date instance")
        if not isinstance(calendar, Calendar):
            raise TypeError("calendar must be a Calendar instance")
        if self is BusinessDayConvention.NONE or calendar.is_business_day(day):
            return day

        if self is BusinessDayConvention.PRECEDING:
            return _roll(day, calendar, -1)

        following = _roll(day, calendar, 1)
        if (
            self is BusinessDayConvention.MODIFIED_FOLLOWING
            and (following.year, following.month) != (day.year, day.month)
        ):
            return _roll(day, calendar, -1)
        return following


def _roll(day: date, calendar: Calendar, direction: int) -> date:
    current = day
    step = timedelta(days=direction)
    while True:
        try:
            current += step
        except OverflowError as exc:
            raise ScheduleError("Cannot adjust date beyond supported calendar range") from exc
        if calendar.is_business_day(current):
            return current
