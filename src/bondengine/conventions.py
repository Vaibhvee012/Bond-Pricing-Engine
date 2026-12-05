"""Yield conventions for interpreting cash-flow exponents."""

from __future__ import annotations

from enum import Enum
from fractions import Fraction

from bondengine.errors import PricingError
from bondengine.schedule import SettledFlows


class YieldConvention(Enum):
    """Compounding convention paired with settlement-relative cash flows."""

    STREET = "street"
    XIRR = "xirr"

    def compounding_frequency(self, bond_frequency: int) -> int:
        """Return ``m`` for ``(1 + y/m) ** -n``."""
        if self is YieldConvention.STREET:
            if (
                not isinstance(bond_frequency, int)
                or isinstance(bond_frequency, bool)
                or bond_frequency not in {1, 2, 4, 12}
            ):
                raise PricingError("Street yield requires frequency 1, 2, 4, or 12")
            return bond_frequency
        return 1

    def exponents(self, flows: SettledFlows) -> tuple[Fraction, ...]:
        """Return convention-specific exponents for each future cash flow."""
        if self is YieldConvention.STREET:
            return flows.n_street
        return flows.t_act365
