"""Tests for bond engine exception types."""

import pytest

from bondengine import (
    BondEngineError,
    PricingError,
    ScheduleError,
    TermSheetError,
)


@pytest.mark.parametrize(
    "error_type",
    [TermSheetError, ScheduleError, PricingError],
)
def test_domain_errors_inherit_from_base(error_type: type[BondEngineError]) -> None:
    error = error_type("invalid bond input")

    assert isinstance(error, BondEngineError)
    assert str(error) == "invalid bond input"


def test_base_error_can_be_raised() -> None:
    with pytest.raises(BondEngineError, match="engine failure"):
        raise BondEngineError("engine failure")
