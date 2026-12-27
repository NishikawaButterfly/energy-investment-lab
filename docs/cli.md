# The scenario file and the CLI

The kernel evaluates assets handed to it as Python objects. The CLI wraps
that in one JSON document — the scenario — so a whole investment case can
be described, versioned, and rerun from a single file. `investlab run`
evaluates a scenario and writes two artifacts; `investlab validate`
checks a file without evaluating anything. `investlab --version` prints
the version that is installed.

## The scenario document

A scenario is a single JSON object. The `asset` block is required; every
other block is optional, and the run evaluates exactly what is present.
The shipped example, [sample-data/scenario.json](../sample-data/scenario.json),
describes a fictional 20 MW solar asset with a 12,000,000 EUR capex, a
7,000,000 EUR loan with a 10% cost of equity, a 25% tax rate, an energy
profile, a five-variant sensitivity spec, and a 200-run Monte Carlo
block — a positive-NPV base case, deliberately contrasting with the
failing worked example in [methodology.md](methodology.md).

| Block | Meaning |
|:------|:--------|
| `schema_version` | `2`. A version `1` scenario still loads if it has no loan. |
| `asset` | Name, project life, capex, revenue streams, fixed opex, escalations, discount rate. |
| `loan` | Principal, rate, and tenor of a single annuity loan, and the cost of equity that goes with it. |
| `fiscal` | Tax rate, straight-line depreciation years, optional capital grant. The grant and a loan may not add up to more than the capex. |
| `energy` | Year-1 energy and degradation, for the levelized cost and for revenues with a price per MWh. An optional year-1 energy at P90, `p90_year_one_energy_mwh`, gives the results on that yield too. |
| `sensitivity` | An ordered list of one-at-a-time variants. |
| `monte_carlo` | Runs, the mandatory seed, and one multiplier distribution per uncertain input: `capex`, `opex`, `energy`, and under `revenue` the name of each stream. |

All rates and escalations are plain fractions, so `0.07` is seven
percent. Distributions are objects with a `kind` of `normal`, `uniform`,
or `triangular` and that kind's parameters — the same closed set the
Monte Carlo layer documents. The seed is required in the file for the
same reason it is required in the code: an unseeded simulation cannot be
re-run to the same numbers, so none of its figures can be checked.

Each entry of `asset.revenues` has a `name` and one of two values for
year 1, which escalates by `escalation_fraction_per_year` every following
year:

- `year_one_amount_eur`, an amount in euros. It does not depend on the
  energy that the asset produces.
- `year_one_price_eur_per_mwh`, a price. The revenue is that price times
  the energy of the year, degradation included, so the scenario needs the
  `energy` block.

`first_year` and `last_year` limit a revenue to some operating years, both
included. Without them it is earned in every year. A contract at a fixed
price and the market after it are then two revenues:

```json
[
  {"name": "contract", "year_one_price_eur_per_mwh": 55.0, "last_year": 12},
  {"name": "market", "year_one_price_eur_per_mwh": 40.0,
   "escalation_fraction_per_year": 0.02, "first_year": 13}
]
```

The price of the second one is still that of year 1, and escalates from
there. The [methodology](methodology.md#a-revenue-with-a-price-per-mwh)
works both cases by hand.

A loan has to come with a cost of equity, `cost_of_equity_fraction`: the
yearly return equity requires with that loan in place, after corporate
tax. There is no default. Equity is paid after the lender, and the
asset's discount rate does not price that risk, so a loan without the
field is refused:

```
error: loan.cost_of_equity_fraction is required; the asset's discount rate does not price the risk the loan adds to equity
```

Version 1 of the scenario had no such field and discounted equity at the
asset's discount rate. To bring a version 1 scenario with a loan up to
date, set `schema_version` to `2` and add `cost_of_equity_fraction` to
the `loan` block.

Loading is deliberately strict. The file has a one-megabyte cap,
duplicate JSON keys are rejected, and an unknown key or a wrong type
fails the whole load with the offending field named — for example
`asset.capex_eur must be a JSON number` or `unknown loan key(s):
balloon_eur`. A scenario either loads completely or not at all. Rules
that span two blocks, such as a loan larger than the capex, are enforced
by the evaluation layers when the scenario runs.

## Commands

```bash
investlab validate --scenario sample-data/scenario.json
investlab run --scenario sample-data/scenario.json --output results
```

`validate` parses the file and prints a JSON summary of what it
contains — the asset, which blocks are present, the variant count, the
Monte Carlo runs and seed — without evaluating anything.

`run` evaluates the base case through the same entry points a direct
library call would use, plus the sensitivity spec and the Monte Carlo
block when present, and writes two artifacts into the output directory:

- `results.json` — every computed number: the base-case metrics, the
  full sensitivity table, and the Monte Carlo summary with its seed, run
  count, and the raw per-run values, so any summary figure can be
  recomputed and checked. `base.funding` holds what the loan, the grant
  and equity pay of the capex. With a loan, `base.equity` also states the
  cost of equity behind every equity NPV in the file. The file carries the
  current `schema_version`, whichever version the scenario had.
- `report.md` — a short committee-style report: the asset in two
  sentences, the assumptions, who pays the capex, the base case, the
  sensitivity table, the Monte Carlo percentiles with the seed stated,
  and the caveats.

Both artifacts render from one evaluation, so they cannot disagree, and
neither embeds a timestamp: the same scenario file always produces
byte-identical output. Writes are staged next to their targets and
published with atomic replaces, and an output directory that already
holds results is never overwritten unless `--force` is passed.

## Conventions the numbers follow

Project NPVs are discounted at the asset's discount rate. Equity NPVs,
the Monte Carlo's included, are discounted at the loan's cost of equity;
without a loan the equity view is the project view, at the asset's
discount rate. The [methodology](methodology.md#the-project-view-and-the-equity-view)
lists the cash flows, taxes, and rate of each view.

The MIRR uses the asset's discount rate as both the finance and the
reinvestment rate. With fiscal rules the sensitivity table shows
after-tax project metrics and the Monte Carlo collects the after-tax
equity view; without them, the pre-tax equivalents. The minimum DSCR
follows the same rule. The report names its tax basis in the label, and
`results.json` in the `tax_basis` field, `after_tax` or `pre_tax`, of
`minimum_dscr` and of the sensitivity block. These are the same
conventions the sensitivity and Monte Carlo layers document — the CLI
adds no arithmetic of its own.
