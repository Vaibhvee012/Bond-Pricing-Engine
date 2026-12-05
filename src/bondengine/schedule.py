"""Bond terms, coupon schedules, and settlement-relative cash flows."""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache

from bondengine.calendar import BusinessDayConvention, Calendar
from bondengine.daycount import DayCount, year_fraction
from bondengine.errors import ScheduleError, TermSheetError

_FREQUENCY_MONTHS = {1: 12, 2: 6, 4: 3, 12: 1}
_FACE_VALUE = Fraction(100)


@dataclass(frozen=True, slots=True)
class Bond:
    """Validated terms for a fixed-rate bond quoted per 100 face."""

    id: str
    coupon_rate: Decimal
    issue_date: date
    maturity: date
    frequency: int
    day_count: DayCount
    redemption: Decimal = Decimal("100")
    eom: bool = False
    pay_adjust: BusinessDayConvention = BusinessDayConvention.NONE
    calendar: Calendar = Calendar()
    amortization: tuple[tuple[date, Decimal], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise TermSheetError("Bond id must be a non-empty string")
        _require_date(self.issue_date, "issue_date")
        _require_date(self.maturity, "maturity")
        if self.maturity <= self.issue_date:
            raise TermSheetError("Maturity must be after issue_date")
        if (
            not isinstance(self.frequency, int)
            or isinstance(self.frequency, bool)
            or self.frequency not in _FREQUENCY_MONTHS
        ):
            raise TermSheetError("Frequency must be one of 1, 2, 4, or 12")
        _validate_decimal(self.coupon_rate, "coupon_rate", allow_zero=True)
        if self.coupon_rate < 0:
            raise TermSheetError("coupon_rate must not be negative")
        _validate_decimal(self.redemption, "redemption", allow_zero=True)
        if self.redemption < 0:
            raise TermSheetError("redemption must not be negative")
        if not isinstance(self.eom, bool):
            raise TermSheetError("eom must be a bool")
        if not isinstance(self.pay_adjust, BusinessDayConvention):
            raise TermSheetError("pay_adjust must be a BusinessDayConvention")
        if not isinstance(self.calendar, Calendar):
            raise TermSheetError("calendar must be a Calendar")
        try:
            parsed_day_count = DayCount.parse(self.day_count)
        except ValueError as exc:
            raise TermSheetError(str(exc)) from exc
        object.__setattr__(self, "day_count", parsed_day_count)

        try:
            amortization = tuple(self.amortization)
        except TypeError as exc:
            raise TermSheetError("amortization must be an iterable of date/fraction pairs") from exc
        object.__setattr__(self, "amortization", amortization)
        self._validate_amortization()

    def _validate_amortization(self) -> None:
        if not self.amortization:
            return
        coupon_dates = set(_coupon_dates(self))
        total = Fraction()
        previous_date: date | None = None
        for item in self.amortization:
            if not isinstance(item, tuple) or len(item) != 2:
                raise TermSheetError(
                    "Each amortization entry must be a (coupon_date, fraction) pair"
                )
            coupon_date, fraction = item
            _require_date(coupon_date, "amortization coupon_date")
            _validate_decimal(fraction, "amortization fraction", allow_zero=True)
            if fraction <= 0 or fraction > 1:
                raise TermSheetError(
                    "Each amortization fraction must be greater than 0 and at most 1"
                )
            if coupon_date not in coupon_dates:
                raise TermSheetError(
                    f"Amortization date {coupon_date} is not an unadjusted coupon date"
                )
            if previous_date is not None and coupon_date <= previous_date:
                raise TermSheetError("Amortization dates must be strictly increasing")
            previous_date = coupon_date
            total += _as_fraction(fraction)
        if total > 1:
            raise TermSheetError("Total amortization must not exceed original face")


@dataclass(frozen=True, slots=True)
class SchedulePeriod:
    """Accrual and payment details for one coupon period."""

    accrual_start: date
    accrual_end: date
    reference_start: date
    reference_end: date
    pay_date: date
    accrual_fraction: Fraction
    interest: Fraction
    principal: Fraction

    @property
    def total(self) -> Fraction:
        """Total coupon and principal cash flow per 100 original face."""
        return self.interest + self.principal


@dataclass(frozen=True, slots=True)
class SettledFlows:
    """Cash flows and timing measures relative to a settlement date."""

    cashflows: tuple[SchedulePeriod, ...]
    accrued_interest: Fraction
    n_street: tuple[Fraction, ...]
    t_act365: tuple[Fraction, ...]
    pay_dates: tuple[date, ...]
    frequency: int = 1
    settlement_date: date | None = None


def build_schedule(bond: Bond) -> tuple[SchedulePeriod, ...]:
    """Build unadjusted accrual periods with business-day-adjusted pay dates."""
    if not isinstance(bond, Bond):
        raise TypeError("bond must be a Bond instance")

    coupon_dates = _coupon_dates(bond)
    if not coupon_dates:
        raise ScheduleError("Bond schedule contains no coupon dates")

    months_per_period = _FREQUENCY_MONTHS[bond.frequency]
    reference_start = _shift_from_maturity(
        bond, len(coupon_dates) * months_per_period
    )
    accrual_start = bond.issue_date
    outstanding = Fraction(1)
    amortization = dict(bond.amortization)
    periods: list[SchedulePeriod] = []

    for index, accrual_end in enumerate(coupon_dates):
        if index:
            reference_start = coupon_dates[index - 1]
            accrual_start = reference_start
        reference_end = accrual_end
        accrual = year_fraction(
            bond.day_count,
            accrual_start,
            accrual_end,
            reference_start,
            reference_end,
            bond.frequency,
        )
        interest = (
            _FACE_VALUE
            * outstanding
            * _as_fraction(bond.coupon_rate)
            * accrual
        )
        amortized_fraction = amortization.get(accrual_end, Decimal(0))
        amortization_fraction = _as_fraction(amortized_fraction)
        amortized_principal = _FACE_VALUE * amortization_fraction
        outstanding -= amortization_fraction
        redemption_principal = Fraction()
        if accrual_end == bond.maturity:
            redemption_principal = (
                _FACE_VALUE
                * outstanding
                * _as_fraction(bond.redemption)
                / 100
            )
            outstanding = Fraction()

        pay_date = bond.pay_adjust.adjust(accrual_end, bond.calendar)
        periods.append(
            SchedulePeriod(
                accrual_start=accrual_start,
                accrual_end=accrual_end,
                reference_start=reference_start,
                reference_end=reference_end,
                pay_date=pay_date,
                accrual_fraction=accrual,
                interest=interest,
                principal=amortized_principal + redemption_principal,
            )
        )
    return tuple(periods)


@lru_cache(maxsize=4096)
def settled_flows(bond: Bond, settle: date) -> SettledFlows:
    """Return future cash flows and settlement measures, cached by bond and date."""
    if not isinstance(bond, Bond):
        raise TypeError("bond must be a Bond instance")
    _require_date(settle, "settle")
    if settle < bond.issue_date:
        raise ScheduleError("Settlement must not be before issue_date")
    if settle >= bond.maturity:
        raise ScheduleError("Settlement must be before maturity")

    schedule = build_schedule(bond)
    for period in schedule:
        if (
            period.pay_date < period.accrual_end
            and period.pay_date < settle < period.accrual_end
        ):
            raise ScheduleError(
                "Settlement cannot fall between adjusted pay date and accrual end"
            )

    accrued_period = next(
        (
            period
            for period in schedule
            if period.accrual_start <= settle < period.accrual_end
        ),
        None,
    )
    accrued = Fraction()
    if accrued_period is not None:
        accrued_fraction = year_fraction(
            bond.day_count,
            accrued_period.accrual_start,
            settle,
            accrued_period.reference_start,
            accrued_period.reference_end,
            bond.frequency,
        )
        period_outstanding = _outstanding_before_period(bond, accrued_period)
        accrued = (
            _FACE_VALUE
            * period_outstanding
            * _as_fraction(bond.coupon_rate)
            * accrued_fraction
        )

    future = tuple(period for period in schedule if period.pay_date > settle)
    if not future:
        return SettledFlows((), accrued, (), (), (), bond.frequency, settle)

    anchor = next(
        (index for index, period in enumerate(schedule) if period.accrual_end >= settle),
        len(schedule) - 1,
    )
    first_period = schedule[anchor]
    first_n = (
        Fraction(first_period.accrual_end.toordinal() - settle.toordinal(),
                 first_period.reference_end.toordinal() - first_period.reference_start.toordinal())
        if settle < first_period.accrual_end
        else Fraction()
    )
    period_indices = {period: index for index, period in enumerate(schedule)}
    n_street = tuple(
        Fraction()
        if period_indices[period] < anchor
        else first_n + period_indices[period] - anchor
        for period in future
    )
    pay_dates = tuple(period.pay_date for period in future)
    t_act365 = tuple(
        Fraction((pay_date - settle).days, 365) for pay_date in pay_dates
    )
    return SettledFlows(
        future, accrued, n_street, t_act365, pay_dates, bond.frequency, settle
    )


def _coupon_dates(bond: Bond) -> tuple[date, ...]:
    months = _FREQUENCY_MONTHS[bond.frequency]
    dates_descending = [bond.maturity]
    periods_back = 1
    while True:
        candidate = _shift_from_maturity(bond, periods_back * months)
        if candidate <= bond.issue_date:
            break
        dates_descending.append(candidate)
        periods_back += 1
    return tuple(reversed(dates_descending))


def _shift_from_maturity(bond: Bond, months_back: int) -> date:
    month_index = bond.maturity.year * 12 + bond.maturity.month - 1 - months_back
    year, month_zero_based = divmod(month_index, 12)
    if year < 1:
        raise ScheduleError("Coupon schedule extends before supported calendar dates")
    month = month_zero_based + 1
    last_day = monthrange(year, month)[1]
    maturity_is_month_end = bond.maturity.day == monthrange(
        bond.maturity.year, bond.maturity.month
    )[1]
    day = (
        last_day
        if bond.eom and maturity_is_month_end
        else min(bond.maturity.day, last_day)
    )
    return date(year, month, day)


def _outstanding_before_period(bond: Bond, period: SchedulePeriod) -> Fraction:
    outstanding = Fraction(1)
    for coupon_date, fraction in bond.amortization:
        if coupon_date >= period.accrual_end:
            break
        outstanding -= _as_fraction(fraction)
    return outstanding


def _as_fraction(value: Decimal) -> Fraction:
    return Fraction(value)


def _validate_decimal(value: object, field: str, *, allow_zero: bool) -> None:
    if not isinstance(value, Decimal):
        raise TermSheetError(f"{field} must be a Decimal")
    if not value.is_finite():
        raise TermSheetError(f"{field} must be finite")
    if not allow_zero and value == 0:
        raise TermSheetError(f"{field} must not be zero")


def _require_date(value: object, field: str) -> None:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise TermSheetError(f"{field} must be a date")
