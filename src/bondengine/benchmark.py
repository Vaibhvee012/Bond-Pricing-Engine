"""Reproducible throughput and pricing-parity benchmark."""

from __future__ import annotations

import argparse
import platform
import sys
import time
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TextIO

import numpy as np

from bondengine.batch import BondBatch
from bondengine.conventions import YieldConvention
from bondengine.reference import dirty_price as oracle_dirty_price
from bondengine.reference import solve_yield as oracle_solve_yield
from bondengine.schedule import settled_flows
from bondengine.synthetic import generate_bonds


@dataclass(frozen=True, slots=True)
class BenchmarkReport:
    """Measured benchmark outputs."""

    rows: int
    compile_rows_per_second: float
    price_rows_per_second: float
    solve_rows_per_second: float
    latency_p50_us: float
    latency_p95_us: float
    latency_p99_us: float
    max_price_parity_error: float
    max_oracle_yield_error: float


def run_benchmark(
    *,
    rows: int = 100_000,
    chunk_size: int = 10_000,
    seed: int = 20261205,
    output: TextIO | None = None,
) -> BenchmarkReport:
    """Run chunked pricing, solve, latency, and Decimal-oracle parity checks."""
    if rows <= 0:
        raise ValueError("rows must be positive")
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    if output is None:
        output = sys.stdout
    started = time.perf_counter()
    bonds = generate_bonds(
        rows,
        seed=seed,
        issue_date=date(2010, 1, 1),
        settlement_date=date(2024, 1, 1),
        maturity_years=(2, 8),
    )
    generation_seconds = time.perf_counter() - started

    schedule_started = time.perf_counter()
    pool_size = min(rows, 2_000)
    flow_pool = tuple(
        settled_flows(bond, date(2024, 1, 1)) for bond in bonds[:pool_size]
    )
    sorted_pool = tuple(sorted(flow_pool, key=lambda flow: len(flow.cashflows)))
    repeats = (rows + pool_size - 1) // pool_size
    sorted_flows = (sorted_pool * repeats)[:rows]
    schedule_seconds = time.perf_counter() - schedule_started

    chunks: list[BondBatch] = []
    compile_started = time.perf_counter()
    for start in range(0, rows, chunk_size):
        chunks.append(
            BondBatch(
                sorted_flows[start : start + chunk_size],
                YieldConvention.STREET,
            )
        )
    compile_seconds = time.perf_counter() - compile_started
    compile_rate = rows / compile_seconds if compile_seconds > 0 else float("inf")

    prices: list[np.ndarray] = []
    yields_per_chunk: list[np.ndarray] = []
    price_started = time.perf_counter()
    for chunk_index, batch in enumerate(chunks):
        yields = _seeded_yields(batch.size, seed + chunk_index)
        yields_per_chunk.append(yields)
        prices.append(batch.dirty(yields))
    price_seconds = time.perf_counter() - price_started
    price_rate = rows / price_seconds if price_seconds > 0 else float("inf")

    solve_started = time.perf_counter()
    for batch, target_prices in zip(chunks, prices, strict=True):
        solution = batch.solve_yield(target_prices)
        if not bool(np.all(solution.converged)):
            raise RuntimeError("Benchmark batch yield solver did not converge")
    solve_seconds = time.perf_counter() - solve_started
    solve_rate = rows / solve_seconds if solve_seconds > 0 else float("inf")

    latency_batch = BondBatch(
        (sorted_flows[0],),
        YieldConvention.STREET,
    )
    latency_yield = float(yields_per_chunk[0][0])
    latency_samples: list[float] = []
    for _ in range(500):
        before = time.perf_counter_ns()
        latency_batch.dirty(latency_yield)
        latency_samples.append((time.perf_counter_ns() - before) / 1000.0)
    p50, p95, p99 = (
        float(value)
        for value in np.percentile(latency_samples, [50, 95, 99])
    )

    audit_indices = _audit_indices(rows)
    max_price_error = 0.0
    max_yield_error = 0.0
    for index in audit_indices:
        flow = sorted_flows[index]
        batch_index = index % chunk_size
        chunk_index = index // chunk_size
        batch_price = prices[chunk_index][batch_index]
        batch_yield = yields_per_chunk[chunk_index][batch_index]
        reference_price = oracle_dirty_price(
            flow,
            Decimal(repr(float(batch_yield))),
            flow.frequency,
            YieldConvention.STREET,
        )
        max_price_error = max(
            max_price_error, abs(batch_price - float(reference_price))
        )
        solved_yield = oracle_solve_yield(
            flow,
            reference_price,
            flow.frequency,
            YieldConvention.STREET,
            x0=Decimal(repr(float(batch_yield))),
            tolerance=Decimal("1e-20"),
        )
        max_yield_error = max(
            max_yield_error, abs(batch_yield - float(solved_yield))
        )

    report = BenchmarkReport(
        rows=rows,
        compile_rows_per_second=compile_rate,
        price_rows_per_second=price_rate,
        solve_rows_per_second=solve_rate,
        latency_p50_us=p50,
        latency_p95_us=p95,
        latency_p99_us=p99,
        max_price_parity_error=max_price_error,
        max_oracle_yield_error=max_yield_error,
    )
    print("Bond engine benchmark", file=output)
    print(f"Python: {platform.python_version()} ({platform.python_implementation()})", file=output)
    print(f"NumPy: {np.__version__}", file=output)
    print(f"Platform: {platform.platform()}", file=output)
    print(f"Rows: {rows:,}; sorted chunk size: {chunk_size:,}", file=output)
    print(
        f"Term generation: {rows / generation_seconds:,.0f} rows/s "
        f"({generation_seconds:.3f}s)",
        file=output,
    )
    print(
        f"Schedule preparation: {pool_size:,} unique rows "
        f"({schedule_seconds:.3f}s); deterministic repetition to {rows:,}",
        file=output,
    )
    print(
        f"Batch compile/preparation: {compile_rate:,.0f} rows/s "
        f"({compile_seconds:.3f}s)",
        file=output,
    )
    print(f"Bulk prices: {price_rate:,.0f} rows/s ({price_seconds:.3f}s)", file=output)
    print(f"Yield solve: {solve_rate:,.0f} rows/s ({solve_seconds:.3f}s)", file=output)
    print(
        "Single-bond dirty-price latency: "
        f"p50={p50:.2f}us p95={p95:.2f}us p99={p99:.2f}us",
        file=output,
    )
    print(
        f"Decimal oracle parity (N={len(audit_indices)}): "
        f"max |price error|={max_price_error:.3e}, "
        f"max |yield error|={max_yield_error:.3e}",
        file=output,
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark the bond pricing engine")
    parser.add_argument("--rows", type=int, default=100_000)
    parser.add_argument("--chunk-size", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=20261205)
    args = parser.parse_args(argv)
    run_benchmark(rows=args.rows, chunk_size=args.chunk_size, seed=args.seed)
    return 0


def _seeded_yields(count: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.uniform(0.005, 0.12, size=count).astype(np.float64)


def _audit_indices(rows: int) -> tuple[int, ...]:
    return tuple(sorted({0, rows // 7, rows // 3, rows // 2, rows - 1}))


if __name__ == "__main__":
    raise SystemExit(main())
