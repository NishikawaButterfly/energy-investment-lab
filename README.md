# Energy Investment Lab

[![CI](https://github.com/NishikawaButterfly/energy-investment-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/NishikawaButterfly/energy-investment-lab/actions/workflows/ci.yml)

A cash-flow and financing model for energy assets: solar, wind, batteries,
pumped hydro, and the hybrids in between. You describe an asset's costs,
revenues, and financing, and it works out the investment case — NPV, IRR,
payback, debt service — with every intermediate number visible and testable.

This project is built in the open, issue by issue. It is a calculation
kernel (plain Python, no heavy dependencies) with a CLI and a reproducible
report on top. Nothing here is investment advice, and every dataset in
this repository is fictional.

## What it does

- **Cash flow.** The year-by-year table of an asset, with its NPV, IRR, MIRR,
  and simple and discounted payback.
- **Revenues.** An amount per year, or a price per MWh that follows the energy
  yield and its degradation. Each can have a first and a last year, so a
  contract and the market price after it are two revenues of one case.
- **Yield.** The results on a P90 yield beside those on the P50 one, and the
  levelized cost: LCOE, or LCOS for storage.
- **Debt.** An annuity loan, the equity cash flows with their IRR and with an
  NPV at the loan's cost of equity, and the DSCR of every year with the weakest
  one flagged.
- **Tax.** Corporate tax with straight-line depreciation, a capital grant and
  losses carried forward without limit, and the metrics after tax.
- **Risk.** One-at-a-time sensitivities, and a Monte Carlo of the capex, the
  opex, the revenues and the yield. It gives percentiles of the NPV and the IRR
  and the probability of a negative NPV. The seed is required, so a simulation
  can be run again to the same numbers.

[docs/methodology.md](docs/methodology.md) has the method and works an example,
and a test compares every figure in it with the model.
[docs/cli.md](docs/cli.md) describes the scenario file and the two commands. The
[issues](https://github.com/NishikawaButterfly/energy-investment-lab/issues)
say what comes next.

## Usage

Install the package and point the CLI at a scenario file:

```bash
python -m pip install -e .
investlab run --scenario sample-data/scenario.json --output results
```

The run writes `results.json`, with every computed number plus the
Monte Carlo seed and run count, and `report.md`, a short report meant
to be read in a few minutes: the assumptions, the base case, the P90 case
if there is one, the sensitivity table, the Monte Carlo percentiles, and
the caveats.
`investlab validate --scenario FILE` checks a scenario file without
evaluating it.

[CHANGELOG.md](CHANGELOG.md) lists what changed in each release, and
[docs/releases.md](docs/releases.md) says how to install and check one.

## Development

Python 3.12 or newer, no runtime dependencies.

```bash
python -m venv .venv
# Activate .venv with the command for your shell.
python -m pip install -e ".[dev]"
python -m unittest discover -s tests
```

## Contributing

[Contributing](CONTRIBUTING.md) says how to report a wrong result and how to propose a
change.

## License

Released under the [MIT License](LICENSE).
