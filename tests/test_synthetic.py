"""Tests for seeded synthetic term-sheet generation."""

from datetime import date

import pytest

from bondengine.schedule import Bond
from bondengine.synthetic import generate_bonds


def test_generation_is_deterministic_for_a_seed() -> None:
    options = {
        "seed": 1234,
        "issue_date": date(2018, 1, 1),
        "settlement_date": date(2024, 1, 1),
        "maturity_years": (2, 6),
    }

    first = generate_bonds(25, **options)
    second = generate_bonds(25, **options)

    assert first == second
    assert len({bond.id for bond in first}) == 25
    assert all(isinstance(bond, Bond) for bond in first)


@pytest.mark.parametrize(
    ("count", "maturity_years"),
    [
        (0, (2, 6)),
        (-1, (2, 6)),
        (True, (2, 6)),
        (1, (0, 6)),
        (1, (7, 6)),
    ],
)
def test_rejects_invalid_generation_arguments(
    count: int, maturity_years: tuple[int, int]
) -> None:
    with pytest.raises(ValueError):
        generate_bonds(count, maturity_years=maturity_years)
