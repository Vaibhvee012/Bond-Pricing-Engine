"""Strict loaders for bond terms and market-data CSV files."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TypeAlias

from bondengine.calendar import BusinessDayConvention, Calendar
from bondengine.curve import ZeroCurve
from bondengine.daycount import DayCount
from bondengine.errors import PricingError, TermSheetError
from bondengine.schedule import Bond

PathLike: TypeAlias = str | Path
_BOND_REQUIRED = {
    "id",
    "coupon_percent",
    "issue_date",
    "maturity",
    "frequency",
    "day_count",
}
_BOND_OPTIONAL = {
    "redemption_percent",
    "eom",
    "pay_adjust",
    "calendar",
    "amortization",
}
_CALENDAR_FIELDS = {"holidays", "weekend"}
_AMORTIZATION_FIELDS = {"coupon_date", "fraction_of_original_face"}
_QUOTE_FIELDS = ("id", "settle", "kind", "value")
_CURVE_FIELDS = ("date", "zero_rate")
_ORDER_BOOK_FIELDS = ("id", "side", "price", "quantity")


@dataclass(frozen=True, slots=True)
class Quote:
    """A single quoted observation from the quotes CSV."""

    id: str
    settle: date
    kind: str
    value: Decimal


@dataclass(frozen=True, slots=True)
class OrderBookEntry:
    """One bid or ask level in an order book."""

    id: str
    side: str
    price: Decimal
    quantity: Decimal


def load_bonds_json(path: PathLike) -> tuple[Bond, ...]:
    """Load a JSON array of strict bond term objects.

    ``coupon_percent`` and ``redemption_percent`` are percentage points in the
    file and are converted to decimal fractions for the engine.
    """
    source = Path(path)
    try:
        with source.open("r", encoding="utf-8") as file:
            data = json.load(file, object_pairs_hook=_reject_duplicate_json_keys)
    except (OSError, json.JSONDecodeError) as exc:
        raise TermSheetError(f"Unable to read bond JSON {source}: {exc}") from exc
    if not isinstance(data, list):
        raise TermSheetError("Bond JSON root must be an array")

    bonds: list[Bond] = []
    seen_ids: set[str] = set()
    for index, record in enumerate(data):
        context = f"bond record {index}"
        if not isinstance(record, dict):
            raise TermSheetError(f"{context} must be a JSON object")
        _check_fields(record, _BOND_REQUIRED, _BOND_OPTIONAL, context, TermSheetError)
        bond_id = record["id"]
        if not isinstance(bond_id, str) or not bond_id.strip():
            raise TermSheetError(f"{context}.id must be a non-empty string")
        if bond_id in seen_ids:
            raise TermSheetError(f"Duplicate bond id: {bond_id}")
        seen_ids.add(bond_id)

        coupon_percent = _decimal_value(
            record["coupon_percent"], f"{context}.coupon_percent", TermSheetError
        )
        if coupon_percent < 0:
            raise TermSheetError(f"{context}.coupon_percent must not be negative")
        redemption_percent = _decimal_value(
            record.get("redemption_percent", 100),
            f"{context}.redemption_percent",
            TermSheetError,
        )
        calendar = _parse_calendar(record.get("calendar", {}), context)
        amortization = _parse_amortization(record.get("amortization", []), context)
        try:
            bonds.append(
                Bond(
                    id=bond_id,
                    coupon_rate=coupon_percent / Decimal(100),
                    issue_date=_date_value(record["issue_date"], f"{context}.issue_date"),
                    maturity=_date_value(record["maturity"], f"{context}.maturity"),
                    frequency=record["frequency"],
                    day_count=DayCount.parse(record["day_count"]),
                    redemption=redemption_percent,
                    eom=_bool_value(record.get("eom", False), f"{context}.eom"),
                    pay_adjust=BusinessDayConvention(
                        record.get("pay_adjust", BusinessDayConvention.NONE.value)
                    ),
                    calendar=calendar,
                    amortization=amortization,
                )
            )
        except (TypeError, ValueError, TermSheetError) as exc:
            raise TermSheetError(f"Invalid {context}: {exc}") from exc
    return tuple(bonds)


def load_quotes_csv(path: PathLike) -> tuple[Quote, ...]:
    """Load quotes with exactly ``id,settle,kind,value`` columns."""
    records = _read_csv(path, _QUOTE_FIELDS)
    quotes: list[Quote] = []
    for line, row in records:
        identifier = _required_text(row["id"], f"quotes line {line} id")
        settle = _date_value(row["settle"], f"quotes line {line} settle", PricingError)
        kind_text = _required_text(row["kind"], f"quotes line {line} kind").lower()
        if kind_text not in {"clean", "dirty", "yield"}:
            raise PricingError(f"Unsupported quote kind {kind_text!r} on line {line}")
        value = _decimal_value(row["value"], f"quotes line {line} value", PricingError)
        quotes.append(Quote(identifier, settle, kind_text, value))
    return tuple(quotes)


def load_curve_csv(path: PathLike, valuation_date: date) -> ZeroCurve:
    """Load curve pillars with exactly ``date,zero_rate`` columns."""
    _require_date(valuation_date, "valuation_date", PricingError)
    records = _read_csv(path, _CURVE_FIELDS)
    dates: list[date] = []
    rates: list[float] = []
    for line, row in records:
        dates.append(_date_value(row["date"], f"curve line {line} date", PricingError))
        rate = _decimal_value(row["zero_rate"], f"curve line {line} zero_rate", PricingError)
        rates.append(float(rate))
    try:
        return ZeroCurve(valuation_date, tuple(dates), tuple(rates))
    except PricingError as exc:
        raise PricingError(f"Invalid curve CSV {path}: {exc}") from exc


def load_order_book_csv(path: PathLike) -> tuple[OrderBookEntry, ...]:
    """Load order-book levels with exactly ``id,side,price,quantity`` columns."""
    records = _read_csv(path, _ORDER_BOOK_FIELDS)
    entries: list[OrderBookEntry] = []
    for line, row in records:
        identifier = _required_text(row["id"], f"order book line {line} id")
        side = _required_text(row["side"], f"order book line {line} side").lower()
        if side not in {"bid", "ask"}:
            raise PricingError(f"Order book side must be bid or ask on line {line}")
        price = _decimal_value(row["price"], f"order book line {line} price", PricingError)
        quantity = _decimal_value(
            row["quantity"], f"order book line {line} quantity", PricingError
        )
        if price <= 0 or quantity <= 0:
            raise PricingError(f"Order book price and quantity must be positive on line {line}")
        entries.append(OrderBookEntry(identifier, side, price, quantity))
    return tuple(entries)


def _parse_calendar(value: object, context: str) -> Calendar:
    if not isinstance(value, dict):
        raise TermSheetError(f"{context}.calendar must be a JSON object")
    _check_fields(value, set(), _CALENDAR_FIELDS, f"{context}.calendar", TermSheetError)
    holidays_value = value.get("holidays", [])
    weekend_value = value.get("weekend", [5, 6])
    if not isinstance(holidays_value, list) or not isinstance(weekend_value, list):
        raise TermSheetError(f"{context}.calendar holidays and weekend must be arrays")
    try:
        holidays = frozenset(
            _date_value(day, f"{context}.calendar holiday") for day in holidays_value
        )
        return Calendar(holidays, frozenset(weekend_value))
    except (TypeError, ValueError) as exc:
        raise TermSheetError(f"Invalid {context}.calendar: {exc}") from exc


def _parse_amortization(
    value: object, context: str
) -> tuple[tuple[date, Decimal], ...]:
    if not isinstance(value, list):
        raise TermSheetError(f"{context}.amortization must be an array")
    entries: list[tuple[date, Decimal]] = []
    for index, entry in enumerate(value):
        entry_context = f"{context}.amortization[{index}]"
        if not isinstance(entry, dict):
            raise TermSheetError(f"{entry_context} must be a JSON object")
        _check_fields(
            entry, _AMORTIZATION_FIELDS, set(), entry_context, TermSheetError
        )
        fraction = _decimal_value(
            entry["fraction_of_original_face"],
            f"{entry_context}.fraction_of_original_face",
            TermSheetError,
        )
        entries.append(
            (
                _date_value(entry["coupon_date"], f"{entry_context}.coupon_date"),
                fraction,
            )
        )
    return tuple(entries)


def _read_csv(path: PathLike, fields: tuple[str, ...]) -> list[tuple[int, dict[str, str]]]:
    source = Path(path)
    try:
        file = source.open("r", encoding="utf-8-sig", newline="")
    except OSError as exc:
        raise PricingError(f"Unable to read CSV {source}: {exc}") from exc
    with file:
        reader = csv.reader(file, strict=True)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise PricingError(f"CSV {source} is empty") from exc
        except csv.Error as exc:
            raise PricingError(f"Malformed CSV {source}: {exc}") from exc
        if tuple(header) != fields:
            raise PricingError(
                f"CSV {source} header must be exactly {','.join(fields)}"
            )
        records: list[tuple[int, dict[str, str]]] = []
        try:
            for line, values in enumerate(reader, start=2):
                if len(values) != len(fields):
                    raise PricingError(
                        f"CSV {source} line {line} must have {len(fields)} fields"
                    )
                if not any(value.strip() for value in values):
                    raise PricingError(f"CSV {source} line {line} is blank")
                records.append((line, dict(zip(fields, values, strict=True))))
        except csv.Error as exc:
            raise PricingError(f"Malformed CSV {source}: {exc}") from exc
    return records


def _check_fields(
    record: dict[str, object],
    required: set[str],
    optional: set[str],
    context: str,
    error_type: type[TermSheetError] | type[PricingError],
) -> None:
    keys = set(record)
    missing = required - keys
    unknown = keys - required - optional
    if missing:
        raise error_type(f"{context} missing fields: {sorted(missing)}")
    if unknown:
        raise error_type(f"{context} has unknown fields: {sorted(unknown)}")


def _decimal_value(
    value: object,
    field: str,
    error_type: type[TermSheetError] | type[PricingError] = PricingError,
) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise error_type(f"{field} must be numeric")
    try:
        result = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise error_type(f"{field} must be numeric") from exc
    if not result.is_finite():
        raise error_type(f"{field} must be finite")
    return result


def _date_value(
    value: object,
    field: str,
    error_type: type[TermSheetError] | type[PricingError] = TermSheetError,
) -> date:
    if not isinstance(value, str):
        raise error_type(f"{field} must be an ISO date string")
    try:
        result = date.fromisoformat(value)
    except ValueError as exc:
        raise error_type(f"{field} must use YYYY-MM-DD format") from exc
    if result.isoformat() != value:
        raise error_type(f"{field} must use YYYY-MM-DD format")
    return result


def _required_text(value: str, field: str) -> str:
    if not value.strip():
        raise PricingError(f"{field} must not be empty")
    return value.strip()


def _bool_value(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise TermSheetError(f"{field} must be a boolean")
    return value


def _require_date(
    value: object,
    field: str,
    error_type: type[PricingError] | type[TermSheetError],
) -> None:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise error_type(f"{field} must be a date")


def _reject_duplicate_json_keys(
    pairs: list[tuple[str, object]],
) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise TermSheetError(f"Duplicate JSON field: {key}")
        result[key] = value
    return result
