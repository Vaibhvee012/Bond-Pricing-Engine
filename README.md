# High-Precision Bond Pricing Engine

Install the project and its test tools with:

```powershell
python -m pip install -e ".[test]"
```

Run the sample pricing, risk, z-spread, and demand report:

```powershell
python -m bondengine demo
```

Run the seeded 100,000-row benchmark (sorted into 10,000-row batches):

```powershell
python -m bondengine benchmark
```

The benchmark reports environment details, term/schedule preparation,
`BondBatch` array-preparation throughput, bulk price and yield-solve rates,
single-row latency percentiles, and a sampled parity audit against the Decimal
reference engine. Use `--rows`, `--chunk-size`, and `--seed` to customize it.
