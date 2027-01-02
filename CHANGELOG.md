# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- The yearly payment of a loan is right for a rate close to zero. For a loan of
  7,000,000 EUR over 15 years it was 373 EUR too high at a rate of 1e-14, and a
  rate of 1e-17 stopped with a division by zero. The report of the
  sample scenario stays the same; the figures of its `results.json` move by at most
  three parts in 10^15. (#68)

## [0.3.0] - 2026-12-27

### Added

- A revenue can have a price per MWh, `year_one_price_eur_per_mwh`, in place of an
  amount in euros. It is multiplied by the energy of each year, so it falls with the
  degradation and with a lower yield. The report says which revenues do. A revenue in
  euros gives the same numbers as before. (#57)
- A scenario can state the energy of year 1 at P90 next to the one at P50. The report and
  `results.json` then have the NPVs, the IRRs, the paybacks, the minimum DSCR and the
  levelized cost on both. `results.json` has a new key, `p90`, which is `null` without it. (#57)
- A revenue can have a `first_year` and a `last_year`, so a contract that ends and
  the market price after it are two revenues of one scenario. A revenue without
  them is earned in every year, as before. The report shows the years of each one.
  (#58)
- The sensitivities and the Monte Carlo can vary the energy of year 1, as `energy_mwh` and
  `energy`, when a revenue has a price per MWh. (#57)
- `investlab --version` prints the version that is installed.
- Files for each release from this one on: the package, its source archive,
  the list of its dependencies (SBOM), and checksums. CI builds them from the tag
  and signs where they come from. `docs/releases.md` says how to install and
  check a release.

### Changed

- In Python, the energy profile belongs to the asset: `Asset` takes it as `energy`, and
  `Scenario` no longer does. `scenario.energy` still reads it.
- A test reads the methodology and compares every figure in it with the model.
  Before, a wrong digit in most of the document went unnoticed (#55).

## [0.2.0] - 2026-12-26

Equity gets a rate of its own, so a scenario file with a loan needs one more
field. With a loan, the equity NPVs of 0.1.0 were discounted at the project's
rate; with fiscal rules, its DSCR left out the tax.

### Added

- The report and `results.json` state who pays the capex at year 0: the loan, the
  grant and equity (#48).
- With a loan and fiscal rules, they also give the after-tax project NPV without
  the loan. The one with it counts the tax that the interest saves, and the report
  called it unlevered (#50).

### Changed

- **Breaking:** with a loan, the equity NPV before tax, after tax and in the
  Monte Carlo is discounted at the loan's own cost of equity instead of the
  asset's discount rate. A loan without one is refused (#39). To update:
  - In a scenario file with a `loan` block, set `schema_version` to `2` and add
    `cost_of_equity_fraction` to the block: the yearly return equity requires
    with that loan in place, after corporate tax, as a fraction, so `0.11` is
    eleven percent. A version 1 file without a loan needs no change.
  - In Python, pass `cost_of_equity_fraction` to `Loan`; it has no default.
  - To get the old equity NPVs back, set it to the asset's discount rate.

  This does not move the project NPVs, the IRRs, the paybacks, the DSCR or the
  sensitivity table. `results.json` now reports `schema_version` 2 and states
  the rate as `base.equity.cost_of_equity_fraction`; `report.md` lists it among
  the assumptions. The methodology sets out the cash flows, taxes and rate of
  the project view and of the equity view.
- The README intro now describes the CLI and the report as shipped features
  rather than future plans (#18).
- Development tools (coverage, mypy, ruff) updated to newer releases; the
  package still has no runtime dependencies.
- The package metadata now declares the license as the SPDX expression
  `MIT`, with `LICENSE` as its license file (PEP 639), in place of the
  deprecated TOML table. Building from source needs setuptools 77 or later.

### Fixed

- A loan and a grant that add up to more than the capex are refused, also in a
  sensitivity variant and in a simulated draw. What was left over went to equity
  at year 0 as if the project had earned it (#48).
- With fiscal rules, the DSCR now counts the tax of the year in the cash
  available for debt service. It was computed before tax, and neither the
  report nor `results.json` said so. The sample's minimum goes from 2.37 to
  2.13. The report names the tax basis next to the ratio; `results.json` has
  it in a new `tax_basis` field of `minimum_dscr` and of the sensitivity
  block (#45).
- The package version in `pyproject.toml` and `investlab.__version__` now
  matches the v0.1.0 release; the tagged code still reported 0.0.1 (#18).
- The source archive now holds the sample scenario, the documentation and the
  changelog that its own tests read. CI installs the wheel and the source archive
  and tests both (#52).

## [0.1.0] - 2026-08-02

First tagged release: a plain-Python cash-flow and financing kernel for energy
assets, with no runtime dependencies. Every worked example in the docs is
hand-calculated and pinned by tests; 250 tests in total. Nothing here is
investment advice.

### Added

- Year-by-year cash-flow engine with escalated revenues and opex, NPV,
  bisection IRR with a sign-change guard, and fractional paybacks (#9).
- Annuity debt: an amortization table that retires the balance to zero,
  DSCR with its minimum year, and equity NPV and IRR (#9).
- MIRR with explicit finance and reinvestment rates, for project and equity
  flows (#10).
- Levelized cost from a degrading energy profile, as LCOE for generation and
  LCOS for storage (#10).
- Corporate tax with straight-line depreciation, deductible loan interest,
  unlimited loss carryforward, and capital grants (#11).
- One-at-a-time sensitivities, capped at 32 runs, with flat CSV-ready result
  rows (#12).
- Seeded Monte Carlo over capex, revenues, and opex with truncated-normal,
  uniform, or triangular distributions; the seed is required, so every
  simulation is reproducible (#13).
- `investlab run` CLI: one scenario file in, `results.json` and a
  committee-style `report.md` out, byte-identical across runs (#14).
- Methodology and CLI documentation, and the Meadowlark Solar Park sample
  scenario (#9, #14).

[Unreleased]: https://github.com/NishikawaButterfly/energy-investment-lab/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/NishikawaButterfly/energy-investment-lab/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/NishikawaButterfly/energy-investment-lab/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/NishikawaButterfly/energy-investment-lab/releases/tag/v0.1.0
