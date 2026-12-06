# High-Precision Bond Pricing Engine

A Python 3.12 bond pricing engine with an exact-rational schedule layer, a
60-digit Decimal reference implementation, and a NumPy float64 batch engine.
Prices, accrued interest, and cash flows are quoted per 100 original face.

## Run

```sh
make run          # Build the Docker image and run the demo
make test         # Build the image and run its pytest suite
make local-run    # Run the demo with the local Python environment
make local-test   # Run tests locally
```

Equivalent direct commands:

```sh
python -m pip install -r requirements-dev.txt
python -m pip install --no-deps --no-build-isolation .
python -m bondengine demo
python -m bondengine benchmark
```

The benchmark defaults to 100,000 rows, sorted into 10,000-row chunks. It
reports environment and batch-preparation rates, price and solve throughput,
single-bond latency percentiles, and sampled parity against the Decimal
reference engine. Set `--rows`, `--chunk-size`, or `--seed` to customize it.

## Architecture flow

```text
strict JSON/CSV loaders
        |
        v
Bond terms --> exact date schedule --> settled cash flows
                  |                         |
             Fraction day counts      STREET / XIRR timing
                                            |
                    +-----------------------+------------------+
                    |                                          |
                    v                                          v
          Decimal reference oracle                    NumPy BondBatch
             price / solve / risk             vector price / solve / risk
                    |                                          |
                    +--------------------+---------------------+
                                         v
                          ZeroCurve / z-spread / demand
                                         |
                                         v
                                  CLI demo / benchmark
```

## Module map

| Module | Responsibility |
|---|---|
| `calendar.py` | Frozen holiday/weekend calendars and business-day adjustment |
| `daycount.py` | Day-count conventions and exact `Fraction` year fractions |
| `schedule.py` | Validated bond terms, coupon periods, amortization, settlement flows |
| `conventions.py` | STREET and XIRR compounding/time exponents |
| `reference.py` | Decimal pricing oracle, yield solving, rounding, analytical risk |
| `batch.py` | Padded float64 cash-flow arrays, vector pricing, risk, solvers |
| `curve.py` | Annual-compounded zero curves, ACT/365 interpolation and extrapolation |
| `demand.py` | Log-log constant-elasticity regression and derived relationships |
| `io.py` | Strict bond JSON, quote, curve, and order-book loaders |
| `synthetic.py` | Reproducible random term sheets |
| `cli.py`, `benchmark.py` | Demo and throughput/parity benchmark entry points |

## Assumptions

- The engine expects coupon rates as decimal fractions in Python terms; bond
  JSON uses `coupon_percent` and converts percentage points to fractions.
- Settlement excludes cash flows paid on the settlement date. Accrued interest
  is based on the unadjusted accrual period; adjusted dates affect payment
  timing.
- `30/360` implements the US/bond-basis rule, and `30E/360` uses the European
  30-day rule. ACT/ACT ICMA requires its schedule reference period.
- STREET yield uses bond payment frequency and periods from settlement;
  XIRR uses annual compounding and actual days divided by 365.
- Zero-curve inputs are continuously dated annual-compounded zero rates,
  linearly interpolated in zero-rate space by date, with flat endpoint
  extrapolation. Z-spread is an additive annual rate spread.
- The batch engine uses float64 for throughput; the Decimal engine is the
  higher-precision reference. The benchmark reports observed parity, not a
  guarantee for every possible term sheet.
- Constant-elasticity demand is unconstrained. Its revenue has no finite unique
  maximizing price; the API returns `None`, or raises when elasticity is -1
  and every positive price yields the same proceeds.

## Limitations

- This is a fixed-rate, single-currency, deterministic engine: no floating-rate
  coupons, inflation linkage, tax, settlement lags, FX, credit/default model,
  stochastic rates, or market calendars beyond explicit holidays/weekends.
- Schedule support covers frequencies 1, 2, 4, and 12 and a short first stub;
  long stubs, irregular amortization timing, and day-count variants outside the
  supported enum are not inferred.
- Curves use simple linear interpolation in zero rates, not log discount
  factors or a bootstrapping methodology.
- The batch solver brackets yields in `[-50%, 1000%]`; targets outside the
  representable bracket are flagged as unconverged.
- The default benchmark repeats a deterministic pool of schedules for the full
  requested row count after preparing up to 2,000 unique schedules, so it
  isolates batch-engine throughput rather than schedule-generation scaling.
