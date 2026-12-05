"""Tests for strict bond and market-data loaders."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from bondengine.errors import PricingError, TermSheetError
from bondengine.schedule import build_schedule
from bondengine.io import (
    load_bonds_json,
    load_curve_csv,
    load_order_book_csv,
    load_quotes_csv,
)

ROOT = Path(__file__).resolve().parents[1]


def _write_json(tmp_path, value: object):
    path = tmp_path / "bonds.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def test_loads_eight_sample_bonds_and_converts_percentage_rates() -> None:
    bonds = load_bonds_json(ROOT / "data" / "bonds.json")

    assert len(bonds) == 8
    assert bonds[0].coupon_rate == Decimal("0.071")
    assert bonds[0].redemption == Decimal("100")
    assert bonds[1].calendar.holidays == frozenset(
        {date(2024, 10, 15), date(2026, 10, 15)}
    )
    assert bonds[2].frequency == 12
    assert bonds[3].coupon_rate == 0
    assert bonds[4].issue_date == date(2024, 2, 15)
    assert bonds[5].amortization[0][1] == Decimal("0.25")
    assert bonds[6].day_count.value == "ACT/ACT ISDA"
    assert bonds[7].redemption == Decimal("105")
    assert all(build_schedule(bond) for bond in bonds)


def test_load_bonds_rejects_missing_and_unknown_fields(tmp_path) -> None:
    base = {
        "id": "A",
        "coupon_percent": "5",
        "issue_date": "2024-01-01",
        "maturity": "2025-01-01",
        "frequency": 1,
        "day_count": "ACT/365F",
    }
    missing = dict(base)
    missing.pop("day_count")
    with pytest.raises(TermSheetError, match="missing fields"):
        load_bonds_json(_write_json(tmp_path, [missing]))

    unknown = dict(base, unsupported="value")
    with pytest.raises(TermSheetError, match="unknown fields"):
        load_bonds_json(_write_json(tmp_path, [unknown]))


def test_load_bonds_rejects_duplicate_ids(tmp_path) -> None:
    record = {
        "id": "DUP",
        "coupon_percent": "5",
        "issue_date": "2024-01-01",
        "maturity": "2025-01-01",
        "frequency": 1,
        "day_count": "ACT/365F",
    }

    with pytest.raises(TermSheetError, match="Duplicate bond id"):
        load_bonds_json(_write_json(tmp_path, [record, record]))


def test_load_bonds_rejects_bad_dates_and_non_boolean_eom(tmp_path) -> None:
    base = {
        "id": "A",
        "coupon_percent": "5",
        "issue_date": "2024-01-01",
        "maturity": "2025-01-01",
        "frequency": 1,
        "day_count": "ACT/365F",
    }
    with pytest.raises(TermSheetError, match="YYYY-MM-DD"):
        load_bonds_json(_write_json(tmp_path, [dict(base, issue_date="01/01/2024")]))
    with pytest.raises(TermSheetError, match="must be a boolean"):
        load_bonds_json(_write_json(tmp_path, [dict(base, eom="false")]))


def test_load_bonds_rejects_duplicate_json_fields(tmp_path) -> None:
    path = tmp_path / "duplicate-field.json"
    path.write_text(
        '[{"id":"A","id":"B","coupon_percent":"5","issue_date":"2024-01-01",'
        '"maturity":"2025-01-01","frequency":1,"day_count":"ACT/365F"}]',
        encoding="utf-8",
    )
    with pytest.raises(TermSheetError, match="Duplicate JSON field"):
        load_bonds_json(path)


def test_load_quotes_csv_uses_strict_schema(tmp_path) -> None:
    path = tmp_path / "quotes.csv"
    path.write_text(
        "id,settle,kind,value\nBOND-1,2024-06-01,clean,99.875\n"
        "BOND-1,2024-06-01,yield,0.0425\n",
        encoding="utf-8",
    )

    quotes = load_quotes_csv(path)

    assert quotes[0].kind == "clean"
    assert quotes[0].value == Decimal("99.875")
    assert quotes[1].kind == "yield"


@pytest.mark.parametrize(
    "content",
    [
        "id,settle,kind,value,extra\nA,2024-01-01,clean,100,x\n",
        "id,settle,kind,value\nA,2024-01-01,unknown,100\n",
        "id,settle,kind,value\nA,not-a-date,clean,100\n",
        "id,settle,kind,value\nA,2024-01-01,clean,NaN\n",
    ],
)
def test_quotes_loader_rejects_malformed_or_unknown_data(
    tmp_path, content: str
) -> None:
    path = tmp_path / "quotes.csv"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(PricingError):
        load_quotes_csv(path)


def test_curve_csv_loads_pillars_and_checks_curve_validation(tmp_path) -> None:
    path = tmp_path / "curve.csv"
    path.write_text(
        "date,zero_rate\n2025-01-01,0.03\n2026-01-01,0.035\n",
        encoding="utf-8",
    )

    curve = load_curve_csv(path, date(2024, 1, 1))

    assert curve.zero_rates == (0.03, 0.035)
    path.write_text(
        "date,zero_rate\n2025-01-01,0.03\n2025-01-01,0.035\n",
        encoding="utf-8",
    )
    with pytest.raises(PricingError, match="strictly increasing"):
        load_curve_csv(path, date(2024, 1, 1))


def test_order_book_csv_loads_and_validates_levels(tmp_path) -> None:
    path = tmp_path / "book.csv"
    path.write_text(
        "id,side,price,quantity\nBOND-1,bid,99.5,1000\nBOND-1,ask,100.25,500\n",
        encoding="utf-8",
    )

    entries = load_order_book_csv(path)

    assert entries[0].side == "bid"
    assert entries[0].price == Decimal("99.5")
    assert entries[1].quantity == Decimal("500")

    path.write_text(
        "id,side,price,quantity\nBOND-1,other,99.5,1000\n",
        encoding="utf-8",
    )
    with pytest.raises(PricingError, match="bid or ask"):
        load_order_book_csv(path)
