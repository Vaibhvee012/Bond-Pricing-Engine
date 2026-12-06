# Yubi Campus Challenge — High-Precision Bond Pricing Engine

## 1. Problem Statement

Build a bond pricing engine that handles realistic coupon schedules, day-count
conventions, settlement, yield, risk, and market inputs while preserving
precision and supporting fast batch calculations.

## 2. Solution Overview

The implementation separates schedule construction from valuation. It uses
exact rational arithmetic for day counts and schedule-derived cash flows, a
60-digit Decimal reference engine as an oracle, and a NumPy float64 engine for
vectorized pricing and yield solving.

## 3. Architecture

Strict JSON/CSV loaders create validated bond terms. The schedule layer
generates maturity-anchored coupon dates, amortization, adjusted pay dates, and
settlement-relative flows. The reference and batch engines consume the same
flows. Zero curves support curve pricing and z-spreads; the demand module
provides constant-elasticity analysis. The CLI exposes a demo and benchmark.

## 4. Quantitative Methods

Supported conventions include 30/360 bond basis, 30E/360, ACT/360, ACT/365F,
ACT/ACT ISDA, and ACT/ACT ICMA. STREET discounting uses payment frequency and
street periods; XIRR uses annual compounding with actual-days/365 exponents.
The reference engine solves yield with bisection and verified Newton polish.
Batch yields and z-spreads use safeguarded vectorized Newton with bisection
fallback. Duration, convexity, DV01, zero-curve interpolation, and log-log
demand regression are implemented analytically.

## 5. Technology

Python 3.12, NumPy 2.3.5, pytest, and Hypothesis. Runtime and transitive
development dependencies are pinned in `requirements-dev.txt`. Docker uses
`python:3.12.8-slim-bookworm`; Make targets provide Docker and local demo/test
workflows.

## 6. Validation and Results

The test suite includes convention and schedule examples, seeded Hypothesis
properties, Decimal-oracle parity, price/yield round trips, finite-difference
risk checks, curve and demand validation, and a 400-bond batch stress test.
Latest local run: **136 tests passed**. The 100,000-row benchmark uses sorted
10,000-row chunks and reports preparation, pricing, solving, latency, and
sampled Decimal-oracle parity. Performance values are environment-dependent.

## 7. Assumptions and Limitations

All quotes are per 100 original face. Settlement-date flows are excluded;
accrual periods remain unadjusted while payment dates may be adjusted.
Zero-curve rates are annual compounded, interpolated linearly in zero-rate
space by ACT/365 date, and extrapolated flat. Constant-elasticity demand has
no finite unique proceeds-maximizing price without additional constraints.
The model is fixed-rate and deterministic; it does not cover floating coupons,
credit/default, FX, taxes, stochastic rates, or market-specific calendars
beyond explicitly supplied weekends and holidays. The batch yield bracket is
-50% to 1000%.

## 8. Running the Submission

```sh
make run
make test
make local-run
make local-test
```

Run `python -m bondengine benchmark` for the default 100,000-row benchmark.
