# Bond Pricing Engine

A deterministic, high-throughput engine for pricing fixed-income bonds. It reads a bond's term sheet,
builds its exact cash-flow schedule, and computes price, yield, risk measures, curve spreads and
price elasticity of demand.

**Highlights**

- Six day-count conventions as exact fractions (no floating-point drift in dates)
- Handles month-end rules, short first periods (stubs), amortising bonds, premium redemption and holiday adjustment
- Fast vectorised pricing (about 2 million prices/second) checked against a 60-digit exact reference engine
- Same input always gives the same output (bit-identical)
- Fails loudly with clear errors instead of returning silent bad numbers

---

## Contents

1. [What problem does it solve?](#1-what-problem-does-it-solve)
2. [Quick start](#2-quick-start)
3. [Worked example](#3-worked-example)
4. [How it works](#4-how-it-works)
5. [Project structure](#5-project-structure)
6. [Conventions and assumptions](#6-conventions-and-assumptions)
7. [Testing](#7-testing)
8. [Benchmarks](#8-benchmarks)
9. [Limitations](#9-limitations)

---

## 1. What problem does it solve?

A bond is a loan: the issuer pays interest (the *coupon*) on set dates and returns the principal at
*maturity*. To price it, every future payment is **discounted** back to today at a chosen **yield**
(the return the buyer wants), and the results are added up.

Doing this accurately in the real world is harder than the formula, because:

| Real-world detail | Why it matters |
|---|---|
| **Day-count conventions** (30/360, ACT/365 ...) | Different bonds count the days between dates differently |
| **Payment schedules** | Monthly, quarterly, half-yearly or yearly, with month-end rules |
| **Odd first periods** | A bond issued mid-period has a short first coupon |
| **Weekends and holidays** | Payments move to a business day |
| **Instalment repayment** | Principal may be repaid in parts |
| **Speed** | Trading systems price thousands of bonds per second |

This engine handles all of the above and also answers: *how does demand change when the price changes?*
(price elasticity of demand).

---

## 2. Quick start

### Run with Docker (one command)

```bash
make run
```

This builds the container and runs the full demo on the sample data in about a minute.
If you do not have `make` (for example plain Windows), run the same thing directly:

```bash
docker build -t bond-pricing-engine .
docker run --rm bond-pricing-engine
```

Run the test suite inside the container:

```bash
docker run --rm bond-pricing-engine python -m pytest
```

### Run without Docker

Requires Python 3.12.

**Windows (PowerShell)**

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
$env:PYTHONPATH="src"
pytest
python -m bondengine demo
```

**Linux / macOS**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
PYTHONPATH=src pytest
PYTHONPATH=src python -m bondengine demo
```

### What the demo prints

1. A table for 8 sample bonds: clean price, accrued interest, dirty price, yield (two conventions),
   modified duration, convexity, DV01 and spread over the curve.
2. A price-elasticity report fitted from a sample order book.
3. A benchmark and an accuracy audit against the exact reference engine.

---

## 3. Worked example

A 3-year bond with a 5% annual coupon, priced at a 6% yield, on a coupon date:

```
price = 5 / 1.06  +  5 / 1.06^2  +  105 / 1.06^3  =  97.3270
```

The same thing using the engine:

```python
from datetime import date
from decimal import Decimal
from bondengine import Bond, BondBatch, DayCount, settled_flows

bond = Bond(
    id="DEMO",
    coupon_rate=Decimal("0.05"),          # 5 % written as a fraction
    issue_date=date(2020, 1, 15),
    maturity=date(2023, 1, 15),
    frequency=1,                          # coupons per year
    day_count=DayCount.THIRTY_360,
    eom=False,
)

flows = settled_flows(bond, date(2020, 1, 15))   # exact cash flows for this settlement date
batch = BondBatch([flows])                       # fast engine (can hold many bonds at once)

print(batch.dirty([0.06]))                       # price from yield   -> [97.32698805]
print(batch.solve_yield([97.32698805]).x)        # yield from price   -> [0.06]
print(batch.risk([0.06]).modified)               # modified duration
```

Terms used:

- **Clean price**: price without accrued interest (what is quoted).
- **Accrued interest**: interest earned since the last coupon date.
- **Dirty price**: clean price + accrued interest (what you actually pay).
- **Modified duration**: percent price change for a 1% change in yield.
- **DV01**: money change in price for a 1 basis point (0.01%) change in yield.

---

## 4. How it works

```
 term sheet (JSON)
        │
        ▼
   Bond  ── validated, immutable
        │  build_schedule()      backward from maturity, month-end rule, stubs,
        ▼                        amortisation, business-day adjusted pay dates   [exact fractions]
 settled_flows(bond, settle)     cash flows, accrued interest, time to each payment   [exact, cached]
        │
        ├──────────────► BondBatch (numpy, float64)       price · yield · risk · z-spread
        │                         fast path, many bonds at once
        │
        └──────────────► reference.py (Decimal, 60 digits)   slow, exact, used to verify the fast path

 market data: quotes CSV + zero curve ──► spreads
 order book CSV ──► demand.py ──► elasticity, clearing price, link to duration
```

**Core formula**

```
Dirty price(y) = sum over payments i of   CashFlow_i × (1 + y/m) ^ (−n_i)
Clean price    = Dirty price − accrued interest
```

Two yield conventions are supported:

| Convention | m | n_i | Typical use |
|---|---|---|---|
| `STREET` | coupons per year | periods from settlement (first one may be fractional) | Standard market quoting |
| `XIRR` | 1 | actual days to payment / 365 | Excel XIRR, common in Indian bond screens |

**Design decisions and why**

| Decision | Reason |
|---|---|
| Dates and schedules use exact `Fraction` | No rounding drift in day counts |
| Pricing uses numpy `float64` | Fast, vectorised over thousands of bonds |
| A 60-digit `Decimal` engine verifies the fast one | Proves numerical accuracy |
| Schedule dates are computed directly from maturity | Avoids the Aug 31 → Feb 28 → Aug 28 drift bug |
| Yield solver is Newton with bisection fallback | Fast, but always safe |
| Risk measures use closed-form derivatives | No approximation from bumping yields |
| Schedules are cached per (bond, settlement date) | Repricing on new yields only costs array maths |
| Errors are explicit exceptions | A wrong price must never look like a valid one |

---

## 5. Project structure

```
.
├── README.md            this file
├── SUBMISSION.md        technical write-up
├── Dockerfile           container definition
├── Makefile             make run / make test
├── requirements.txt     runtime dependencies (pinned)
├── requirements-dev.txt full pinned test environment
├── data/                sample bonds, quotes, zero curve, order book
├── src/bondengine/
│   ├── daycount.py      day-count conventions (exact fractions)
│   ├── calendar.py      holidays and business-day adjustment
│   ├── schedule.py      Bond term sheet, schedule generation, settlement cash flows
│   ├── conventions.py   STREET and XIRR yield conventions
│   ├── reference.py     exact Decimal engine and quote rounding
│   ├── batch.py         fast vectorised pricing, yield solver, risk, z-spread
│   ├── curve.py         zero curve with interpolation
│   ├── demand.py        price elasticity of demand
│   ├── io.py            strict input loaders
│   ├── synthetic.py     seeded random bonds for stress tests
│   ├── benchmark.py     speed and accuracy benchmark
│   └── cli.py           command-line demo
└── tests/               automated tests
```

---

## 6. Conventions and assumptions

- All prices are **per 100 of face value**.
- Coupon rates are written as **percent in the data files** and stored as **fractions** in the engine.
- **Accrual periods are not adjusted** for weekends; only payment dates move.
- `STREET` yield ignores payment-date shifts; `XIRR` uses them.
- Settling **on** a coupon date means that coupon has already been paid (accrued interest = 0).
- Settling between an adjusted payment date and the accrual end (possible with preceding or
  modified-following rolls) is **rejected** with `ScheduleError` rather than guessed.
- Yields are searched in the range −50% to 1000%. A price outside what that range can produce is
  flagged as not converged and `require_all()` raises `PricingError`.

---

## 7. Testing

```bash
pytest
```

The suite covers:

| Kind | Examples |
|---|---|
| Known answers | Hand-calculated bond prices, par bond prices at exactly 100, zero-coupon closed form |
| Day counts | Leap years, 30/360 month-end rules, additivity of actual-day conventions |
| Schedules | Month-end rule, no date drift, stubs, amortisation, holiday rolls |
| Accuracy | Fast engine vs the 60-digit reference engine |
| Math checks | Duration, convexity and DV01 vs finite differences |
| Properties (Hypothesis) | Price falls as yield rises, price → yield → price round trip, y = 0 gives the undiscounted sum |
| Stress | Hundreds of random bonds across all conventions |
| Failure modes | Settlement after maturity, unsolvable prices, bad term sheets, malformed files |

---

## 8. Benchmarks

Run `make run` (or `python -m bondengine demo`) to reproduce on your machine. Results from a
reference single-threaded run (5,000 random term sheets, 100,000 priced rows):

| Measure | Result |
|---|---|
| Bulk pricing | about 2 million prices per second |
| Price + full risk, 100,000 rows | about 0.2 seconds |
| Yield solve (price → yield) | about 60,000 per second, 100% converged |
| Single-bond price latency (warm) | p50 about 5 µs, p99 about 14 µs |
| Accuracy vs exact engine | max price error about 1e-12 per 100 |
| Round-trip yield error | at most about 1e-12 |

Numbers depend on your hardware. The environment (Python, NumPy versions, seed) is printed at the
start of the benchmark.

---

## 9. Limitations

- Not implemented: 30E/360 ISDA with February end-of-month adjustment, long first stubs,
  floating-rate or step-up coupons, embedded options, ex-coupon and record-date rules.
- Yield-to-call can be done by re-dating the bond to the call date and call price.
- Building a new schedule takes about 1.5 ms (exact arithmetic), so the first pricing of a large
  new book is dominated by schedule compilation. Repricing is much faster because schedules are cached.
- Mixed-length books are padded to the longest schedule. Sorting by length and chunking, as the
  benchmark does, keeps memory under control.
- Constant-elasticity demand is a local approximation, trustworthy only within the observed price range.