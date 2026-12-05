"""Stress test for synthetic bond construction and batch pricing."""

from datetime import date

import numpy as np

from bondengine.batch import BondBatch
from bondengine.conventions import YieldConvention
from bondengine.schedule import settled_flows
from bondengine.synthetic import generate_bonds


def test_400_bond_synthetic_stress_pricing_and_yield_round_trip() -> None:
    settlement = date(2024, 1, 1)
    bonds = generate_bonds(
        400,
        seed=20261205,
        issue_date=date(2010, 1, 1),
        settlement_date=settlement,
        maturity_years=(2, 8),
    )
    flows = tuple(settled_flows(bond, settlement) for bond in bonds)
    batch = BondBatch(flows, YieldConvention.STREET)
    yields = np.linspace(0.01, 0.10, len(bonds), dtype=np.float64)

    prices = batch.dirty(yields)
    solution = batch.solve_yield(prices)

    assert batch.cashflows.shape[0] == 400
    assert batch.cashflows.shape == batch.exponents.shape
    assert np.all(np.isfinite(prices))
    assert solution.converged.all()
    np.testing.assert_allclose(solution.require_all(), yields, atol=2e-10, rtol=0)
