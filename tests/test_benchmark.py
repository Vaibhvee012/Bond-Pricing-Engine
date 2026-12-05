"""Smoke tests for benchmark and command-line entry points."""

from io import StringIO

import pytest

from bondengine.benchmark import run_benchmark
from bondengine.cli import main


def test_small_benchmark_reports_throughput_and_oracle_audit() -> None:
    output = StringIO()

    report = run_benchmark(
        rows=30,
        chunk_size=10,
        seed=7,
        output=output,
    )

    rendered = output.getvalue()
    assert report.rows == 30
    assert report.compile_rows_per_second > 0
    assert report.price_rows_per_second > 0
    assert report.solve_rows_per_second > 0
    assert report.latency_p50_us > 0
    assert "Batch compile/preparation" in rendered
    assert "Decimal oracle parity" in rendered
    assert report.max_price_parity_error < 1e-10
    assert report.max_oracle_yield_error < 1e-10


def test_cli_demo_prints_pricing_risk_spreads_and_demand(capsys) -> None:
    assert main(["demo"]) == 0

    output = capsys.readouterr().out
    assert "Bond pricing and risk demo" in output
    assert "Z-spreads" in output
    assert "Yield semi-elasticity" in output
    assert "Elasticity" in output
    assert "R-squared" in output


def test_cli_benchmark_subcommand_accepts_small_row_count(capsys) -> None:
    assert main(["benchmark", "--rows", "20", "--chunk-size", "10"]) == 0

    assert "Rows: 20" in capsys.readouterr().out
