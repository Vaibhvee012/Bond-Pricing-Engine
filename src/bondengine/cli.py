"""Command-line demonstrations and benchmarks."""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import numpy as np

from bondengine.batch import BondBatch
from bondengine.benchmark import run_benchmark
from bondengine.conventions import YieldConvention
from bondengine.curve import ZeroCurve
from bondengine.demand import fit_constant_elasticity
from bondengine.io import load_bonds_json
from bondengine.reference import round_quote
from bondengine.schedule import settled_flows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bondengine")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("demo", help="run the pricing and risk demo")
    benchmark_parser = subparsers.add_parser(
        "benchmark", help="run the throughput and oracle benchmark"
    )
    benchmark_parser.add_argument("--rows", type=int, default=100_000)
    benchmark_parser.add_argument("--chunk-size", type=int, default=10_000)
    benchmark_parser.add_argument("--seed", type=int, default=20261205)
    args = parser.parse_args(argv)

    if args.command == "benchmark":
        run_benchmark(
            rows=args.rows,
            chunk_size=args.chunk_size,
            seed=args.seed,
        )
        return 0
    _run_demo()
    return 0


def _run_demo() -> None:
    data_path = Path.cwd() / "data" / "bonds.json"
    if not data_path.is_file():
        data_path = Path(__file__).resolve().parents[2] / "data" / "bonds.json"
    bonds = load_bonds_json(data_path)
    settlement = date(2025, 1, 15)
    flows = tuple(settled_flows(bond, settlement) for bond in bonds)
    batch = BondBatch(flows, YieldConvention.STREET)
    yields = np.full(len(bonds), 0.045, dtype=np.float64)
    dirty_prices = batch.dirty(yields)
    clean_prices = batch.clean(yields)
    metrics = batch.risk(yields)

    print("Bond pricing and risk demo (prices per 100 face)")
    print(
        f"{'ID':<24} {'Yield':>8} {'Dirty':>10} {'Clean':>10} "
        f"{'MacDur':>9} {'ModDur':>9} {'Convexity':>11} {'DV01':>9}"
    )
    for index, bond in enumerate(bonds):
        print(
            f"{bond.id:<24} {yields[index]:>8.3%} "
            f"{round_quote(dirty_prices[index]):>10} "
            f"{round_quote(clean_prices[index]):>10} "
            f"{metrics.macaulay_duration[index]:>9.4f} "
            f"{metrics.modified_duration[index]:>9.4f} "
            f"{metrics.convexity[index]:>11.4f} "
            f"{metrics.dv01[index]:>9.5f}"
        )

    curve = ZeroCurve(
        settlement,
        (
            date(2026, 1, 15),
            date(2028, 1, 15),
            date(2030, 1, 15),
            date(2040, 1, 15),
        ),
        (0.035, 0.0375, 0.04, 0.042),
    )
    known_spreads = np.full(len(bonds), 0.0075)
    curve_dirty = batch.dirty_from_curve(curve, known_spreads)
    observed_clean = curve_dirty - batch.accrued_interest
    spreads = batch.z_spread(curve, observed_clean).require_all()
    print("\nZ-spreads against illustrative zero curve")
    for bond, spread in zip(bonds, spreads, strict=True):
        print(f"{bond.id:<24} {spread:>9.4%}")

    demand_prices = np.linspace(95, 105, 12)
    demand_quantities = 2500 * demand_prices**-1.4
    demand = fit_constant_elasticity(demand_prices, demand_quantities)
    reference_price = 100.0
    reference_quantity = float(demand.quantity(reference_price))
    semielasticity = float(
        demand.yield_semi_elasticity(
            float(np.mean(metrics.modified_duration)),
            float(np.mean(dirty_prices)),
            float(np.mean(clean_prices)),
        )
    )
    print("\nIllustrative constant-elasticity demand")
    print(f"Elasticity: {demand.epsilon:.4f} (SE {demand.standard_error:.4f})")
    print(f"95% CI: [{demand.ci_lower:.4f}, {demand.ci_upper:.4f}]")
    print(f"R-squared: {demand.r_squared:.6f}")
    print(f"Quantity at price 100: {reference_quantity:.4f}")
    print(f"Yield semi-elasticity (d ln Q / dy): {semielasticity:.4f}")
    print(f"Proceeds-maximizing price: {demand.proceeds_maximising_price()}")


if __name__ == "__main__":
    raise SystemExit(main())
