"""The reporting layer: evaluate a scenario once, render every artifact from it.

``evaluate_scenario`` runs the base case through the existing entry
points, plus the sensitivity spec and the Monte Carlo block when the
scenario carries them, and returns one frozen evaluation.
``results_payload`` and ``render_report`` both read that evaluation and
never recompute a number, so the JSON results and the Markdown report
cannot disagree. Neither function touches a file, prints, or looks at
the clock: the same scenario always renders the same bytes.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any

from investlab.debt import DscrRow, FinancedResult, evaluate_financed_project
from investlab.fiscal import FiscalResult, evaluate_after_tax
from investlab.io import SCENARIO_SCHEMA_VERSION, Scenario
from investlab.metrics import levelized_cost, modified_internal_rate_of_return
from investlab.models import PricedRevenue
from investlab.montecarlo import MonteCarloResult, run_monte_carlo
from investlab.sensitivity import SensitivityResult, run_sensitivity


@dataclass(frozen=True, slots=True)
class ScenarioEvaluation:
    """Everything one scenario evaluates to, in one frozen object.

    The MIRR covers the after-tax project cash flows when fiscal rules
    exist and the pre-tax project flows otherwise, with the asset's
    discount rate as both the finance and the reinvestment rate — the
    same convention the sensitivity layer documents.

    The after-tax project figures count the tax that the loan's interest
    saves. ``after_tax_npv_without_loan_eur`` does not: it is the NPV of
    the same case with no loan, or ``None`` without fiscal rules.
    """

    scenario: Scenario
    financed: FinancedResult
    fiscal_result: FiscalResult | None
    after_tax_npv_without_loan_eur: float | None
    mirr_fraction: float | None
    lcoe_eur_per_mwh: float | None
    sensitivity: SensitivityResult | None
    monte_carlo: MonteCarloResult | None
    p90: ScenarioEvaluation | None = None
    """The same case on the P90 yield, without sensitivities or simulation."""

    @property
    def minimum_dscr_row(self) -> DscrRow | None:
        """The weakest year of the loan: after tax when fiscal rules exist."""

        if self.fiscal_result is not None:
            return self.fiscal_result.after_tax_minimum_dscr_row
        return self.financed.minimum_dscr_row


def evaluate_scenario(scenario: Scenario) -> ScenarioEvaluation:
    """Evaluate everything the scenario carries through the existing layers.

    The base case always runs; the sensitivity spec and the Monte Carlo
    block run only when present. Every number comes from the same entry
    points a direct library call would use.
    """

    asset, loan, fiscal = scenario.asset, scenario.loan, scenario.fiscal
    fiscal_result = evaluate_after_tax(asset, fiscal, loan) if fiscal is not None else None
    financed = (
        fiscal_result.financed
        if fiscal_result is not None
        else evaluate_financed_project(asset, loan)
    )
    cash_flows = (
        fiscal_result.after_tax_cash_flows_eur
        if fiscal_result is not None
        else financed.project.cash_flows_eur
    )
    without_loan = evaluate_after_tax(asset, fiscal) if fiscal is not None else None
    return ScenarioEvaluation(
        scenario=scenario,
        financed=financed,
        fiscal_result=fiscal_result,
        after_tax_npv_without_loan_eur=(
            without_loan.after_tax_npv_eur if without_loan is not None else None
        ),
        mirr_fraction=modified_internal_rate_of_return(
            cash_flows, asset.discount_rate_fraction, asset.discount_rate_fraction
        ),
        lcoe_eur_per_mwh=(
            levelized_cost(asset, scenario.energy) if scenario.energy is not None else None
        ),
        sensitivity=(
            run_sensitivity(asset, scenario.sensitivity, loan, fiscal)
            if scenario.sensitivity is not None
            else None
        ),
        monte_carlo=(
            run_monte_carlo(
                asset,
                scenario.monte_carlo.distributions,
                scenario.monte_carlo.runs,
                scenario.monte_carlo.seed,
                loan=loan,
                fiscal=fiscal,
            )
            if scenario.monte_carlo is not None
            else None
        ),
        p90=(
            evaluate_scenario(
                replace(
                    scenario,
                    asset=replace(asset, energy=scenario.p90_energy),
                    sensitivity=None,
                    monte_carlo=None,
                    p90_energy=None,
                )
            )
            if scenario.p90_energy is not None
            else None
        ),
    )


def _funding(scenario: Scenario) -> dict[str, float]:
    """What the loan, the grant and equity pay of the capex at year 0."""

    loan = scenario.loan.principal_eur if scenario.loan is not None else 0.0
    grant = scenario.fiscal.grant_eur if scenario.fiscal is not None else 0.0
    equity = max(0.0, scenario.asset.capex_eur - loan - grant)
    return {"loan_eur": loan, "grant_eur": grant, "equity_eur": equity}


def _figures(evaluation: ScenarioEvaluation) -> dict[str, Any]:
    """The figures of one case, as the results file has them."""

    financed = evaluation.financed
    project = financed.project
    tax_basis = "after_tax" if evaluation.fiscal_result is not None else "pre_tax"
    figures: dict[str, Any] = {
        "project": {
            "npv_eur": project.npv_eur,
            "irr_fraction": project.irr_fraction,
            "simple_payback_years": project.simple_payback_years,
            "discounted_payback_years": project.discounted_payback_years,
        },
        "mirr_fraction": evaluation.mirr_fraction,
        "equity": None,
        "after_tax": None,
        "minimum_dscr": None,
        "lcoe_eur_per_mwh": evaluation.lcoe_eur_per_mwh,
    }
    if financed.loan is not None:
        figures["equity"] = {
            "npv_eur": financed.equity_npv_eur,
            "irr_fraction": financed.equity_irr_fraction,
            "cost_of_equity_fraction": financed.equity_discount_rate_fraction,
        }
    minimum = evaluation.minimum_dscr_row
    if minimum is not None:
        figures["minimum_dscr"] = {"tax_basis": tax_basis, **asdict(minimum)}
    if evaluation.fiscal_result is not None:
        taxed = evaluation.fiscal_result
        figures["after_tax"] = {
            "npv_eur": taxed.after_tax_npv_eur,
            "npv_without_loan_eur": evaluation.after_tax_npv_without_loan_eur,
            "irr_fraction": taxed.after_tax_irr_fraction,
            "simple_payback_years": taxed.after_tax_simple_payback_years,
            "discounted_payback_years": taxed.after_tax_discounted_payback_years,
            "equity_npv_eur": taxed.after_tax_equity_npv_eur,
            "equity_irr_fraction": taxed.after_tax_equity_irr_fraction,
        }
    return figures


def results_payload(evaluation: ScenarioEvaluation) -> dict[str, Any]:
    """Every computed number as one JSON-ready dictionary.

    The Monte Carlo section keeps the seed, the run count, and the raw
    per-run values, so any summary figure can be recomputed and checked.
    """

    tax_basis = "after_tax" if evaluation.fiscal_result is not None else "pre_tax"
    p90 = evaluation.p90
    payload: dict[str, Any] = {
        "schema_version": SCENARIO_SCHEMA_VERSION,
        "asset_name": evaluation.scenario.asset.name,
        "units": {
            "money": "EUR",
            "rates": "fraction per year",
            "payback": "years",
            "energy": "MWh",
            "levelized_cost": "EUR/MWh",
        },
        "base": {"funding": _funding(evaluation.scenario), **_figures(evaluation)},
        "p90": (
            {"year_one_energy_mwh": p90.scenario.year_one_energy_mwh, **_figures(p90)}
            if p90 is not None
            else None
        ),
        "sensitivity": None,
        "monte_carlo": None,
    }
    if evaluation.sensitivity is not None:
        payload["sensitivity"] = {
            "run_count": len(evaluation.sensitivity.rows),
            "tax_basis": tax_basis,
            "rows": [asdict(row) for row in evaluation.sensitivity.rows],
        }
    if evaluation.monte_carlo is not None:
        simulation = evaluation.monte_carlo
        payload["monte_carlo"] = {
            "seed": simulation.seed,
            "runs": simulation.runs,
            "npv_mean_eur": simulation.npv_mean_eur,
            "npv_stddev_eur": simulation.npv_stddev_eur,
            "npv_percentiles_eur": asdict(simulation.npv_percentiles_eur),
            "probability_npv_negative": simulation.probability_npv_negative,
            "irr_percentiles_fraction": (
                asdict(simulation.irr_percentiles_fraction)
                if simulation.irr_percentiles_fraction is not None
                else None
            ),
            "irr_defined_count": simulation.irr_defined_count,
            "irr_undefined_count": simulation.irr_undefined_count,
            "npv_values_eur": list(simulation.npv_values_eur),
            "irr_values_fraction": list(simulation.irr_values_fraction),
        }
    return payload


def _eur(value: float) -> str:
    return f"{value:,.0f} EUR"


def _percent(value: float) -> str:
    return f"{value * 100:.2f}%"


def _fraction_cell(value: float | None) -> str:
    return "—" if value is None else _percent(value)


def _payback_cell(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"


def _spoken_list(items: list[str]) -> str:
    *head, tail = items
    if not head:
        return tail
    if len(head) == 1:
        return f"{head[0]} and {tail}"
    return ", ".join(head) + ", and " + tail


def _table(header: tuple[str, ...], rows: Sequence[tuple[str, ...]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |"]
    lines.append("|" + "|".join([":---"] + ["---:"] * (len(header) - 1)) + "|")
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return lines


def _asset_paragraph(scenario: Scenario) -> str:
    asset = scenario.asset
    streams = ", ".join(stream.name for stream in asset.revenues)
    first = (
        f"{asset.name} spends {_eur(asset.capex_eur)} at year 0 and operates for "
        f"{asset.project_life_years} years, earning revenue from {streams} against "
        "a fixed operating cost."
    )
    loan, fiscal = scenario.loan, scenario.fiscal
    if loan is not None and fiscal is not None:
        second = (
            f"The case is financed with a {_eur(loan.principal_eur)} loan at "
            f"{_percent(loan.rate_fraction)} over {loan.tenor_years} years and taxed at "
            f"{_percent(fiscal.tax_rate_fraction)} with straight-line depreciation over "
            f"{fiscal.depreciation_years} years."
        )
    elif loan is not None:
        second = (
            f"The case is financed with a {_eur(loan.principal_eur)} loan at "
            f"{_percent(loan.rate_fraction)} over {loan.tenor_years} years, "
            "with no fiscal rules applied."
        )
    elif fiscal is not None:
        second = (
            f"The case carries no debt and is taxed at {_percent(fiscal.tax_rate_fraction)} "
            f"with straight-line depreciation over {fiscal.depreciation_years} years."
        )
    else:
        second = "The case carries no debt and no fiscal rules, so every view is the project's."
    return f"{first} {second}"


def _assumption_rows(scenario: Scenario) -> list[tuple[str, ...]]:
    asset = scenario.asset
    rows: list[tuple[str, ...]] = [
        ("Capex", _eur(asset.capex_eur)),
        ("Project life", f"{asset.project_life_years} years"),
    ]
    for stream in asset.revenues:
        if isinstance(stream, PricedRevenue):
            word, base = "Price", f"{stream.year_one_price_eur_per_mwh:,.2f} EUR/MWh"
        else:
            word, base = "Revenue", _eur(stream.year_one_amount_eur)
        rows.append((f"{word}, {stream.name} (year 1)", base))
        rows.append(
            (
                f"{word} escalation, {stream.name}",
                f"{_percent(stream.escalation_fraction_per_year)} per year",
            )
        )
        first, last = stream.first_year or 1, stream.last_year or asset.project_life_years
        rows.append((f"Revenue years, {stream.name}", f"{first} to {last}"))
    rows.append(("Fixed opex (year 1)", _eur(asset.fixed_opex_eur)))
    rows.append(
        ("Opex escalation", f"{_percent(asset.opex_escalation_fraction_per_year)} per year")
    )
    rows.append(("Discount rate", _percent(asset.discount_rate_fraction)))
    if scenario.loan is not None:
        loan = scenario.loan
        rows.append(("Loan principal", _eur(loan.principal_eur)))
        rows.append(("Loan rate", _percent(loan.rate_fraction)))
        rows.append(("Loan tenor", f"{loan.tenor_years} years"))
        rows.append(("Cost of equity", _percent(loan.cost_of_equity_fraction)))
    if scenario.fiscal is not None:
        fiscal = scenario.fiscal
        rows.append(("Tax rate", _percent(fiscal.tax_rate_fraction)))
        rows.append(("Depreciation", f"straight-line over {fiscal.depreciation_years} years"))
        rows.append(("Capital grant", _eur(fiscal.grant_eur) if fiscal.grant_eur else "none"))
    if scenario.energy is not None:
        energy = scenario.energy
        rows.append(("Energy (year 1)", f"{energy.year_one_energy_mwh:,.0f} MWh"))
        rows.append(
            ("Energy degradation", f"{_percent(energy.degradation_fraction_per_year)} per year")
        )
        followers = ", ".join(asset.revenues_that_follow_the_energy)
        rows.append(("Revenues that follow the energy", followers or "none"))
    return rows


def _funding_rows(scenario: Scenario) -> list[tuple[str, ...]]:
    capex = scenario.asset.capex_eur
    funding = _funding(scenario)
    sources = [("Loan", funding["loan_eur"]), ("Grant", funding["grant_eur"])]
    rows = [source for source in sources if source[1]]
    rows += [("Equity", funding["equity_eur"]), ("Capex", capex)]
    return [(name, _eur(amount), _percent(amount / capex)) for name, amount in rows]


def _metric_rows(evaluation: ScenarioEvaluation) -> list[tuple[str, ...]]:
    """The figures of one case, as the report has them."""

    financed = evaluation.financed
    project = financed.project
    taxed = evaluation.fiscal_result
    rows: list[tuple[str, ...]] = [
        ("Project NPV (pre-tax)", _eur(project.npv_eur)),
        ("Project IRR (pre-tax)", _fraction_cell(project.irr_fraction)),
    ]
    if financed.loan is not None:
        rows.append(("Equity NPV (pre-tax)", _eur(financed.equity_npv_eur)))
        rows.append(("Equity IRR (pre-tax)", _fraction_cell(financed.equity_irr_fraction)))
    if taxed is not None:
        rows.append(("Project NPV (after tax)", _eur(taxed.after_tax_npv_eur)))
        without_loan = evaluation.after_tax_npv_without_loan_eur
        if financed.loan is not None and without_loan is not None:
            rows.append(("Project NPV (after tax, without the loan)", _eur(without_loan)))
        rows.append(("Project IRR (after tax)", _fraction_cell(taxed.after_tax_irr_fraction)))
        rows.append(("Equity NPV (after tax)", _eur(taxed.after_tax_equity_npv_eur)))
        rows.append(
            ("Equity IRR (after tax)", _fraction_cell(taxed.after_tax_equity_irr_fraction))
        )
        simple = taxed.after_tax_simple_payback_years
        discounted = taxed.after_tax_discounted_payback_years
        mirr_label = "MIRR (after-tax project flows)"
        tax_basis = "after tax"
    else:
        simple = project.simple_payback_years
        discounted = project.discounted_payback_years
        mirr_label = "MIRR (project flows)"
        tax_basis = "pre-tax"
    rows.append((mirr_label, _fraction_cell(evaluation.mirr_fraction)))
    simple_cell = "never" if simple is None else f"{simple:.2f} years"
    discounted_cell = "never" if discounted is None else f"{discounted:.2f} years"
    rows.append((f"Simple payback ({tax_basis})", simple_cell))
    rows.append((f"Discounted payback ({tax_basis})", discounted_cell))
    minimum = evaluation.minimum_dscr_row
    if minimum is not None:
        rows.append((f"Minimum DSCR ({tax_basis})", f"{minimum.dscr:.2f} (year {minimum.year})"))
    if evaluation.lcoe_eur_per_mwh is not None:
        rows.append(("Levelized cost of energy", f"{evaluation.lcoe_eur_per_mwh:.2f} EUR/MWh"))
    return rows


def _p90_lines(p50: ScenarioEvaluation, p90: ScenarioEvaluation) -> list[str]:
    """The base case beside the same case on the P90 yield."""

    rows = [
        (*of_p50, of_p90[-1])
        for of_p50, of_p90 in zip(_metric_rows(p50), _metric_rows(p90), strict=True)
    ]
    return [
        "The base case takes the yield that is exceeded with a probability of 50% (P50). "
        "This table sets it beside the yield that is exceeded with 90% (P90): "
        f"{p90.scenario.year_one_energy_mwh:,.0f} MWh in year 1 instead of "
        f"{p50.scenario.year_one_energy_mwh:,.0f}, with the same degradation.",
        "",
        *_table(("Metric", "P50", "P90"), rows),
    ]


def _base_case_lines(evaluation: ScenarioEvaluation) -> list[str]:
    financed = evaluation.financed
    taxed = evaluation.fiscal_result
    rate = evaluation.scenario.asset.discount_rate_fraction
    headline_npv = taxed.after_tax_npv_eur if taxed is not None else financed.project.npv_eur
    basis = "after-tax project" if taxed is not None else "project"
    verdict = "clears" if headline_npv > 0 else "does not clear"
    closing = (
        f"The {basis} NPV is {_eur(headline_npv)} at the {_percent(rate)} discount "
        f"rate, so the case {verdict} its hurdle. The MIRR uses that same rate as "
        "both the finance and the reinvestment rate."
    )
    if financed.loan is not None:
        closing += (
            " Every equity NPV in this report is discounted at the "
            f"{_percent(financed.equity_discount_rate_fraction)} cost of equity instead."
        )
        if taxed is not None:
            closing += (
                " The after-tax project figures count the tax that the loan's interest "
                "saves; the NPV without the loan does not."
            )
    lines = _table(("Metric", "Value"), _metric_rows(evaluation))
    lines.append("")
    lines.append(closing)
    return lines


def _sensitivity_lines(evaluation: ScenarioEvaluation) -> list[str]:
    result = evaluation.sensitivity
    if result is None:
        return ["The scenario requests no sensitivity variants."]
    levered = evaluation.financed.loan is not None
    basis = "after-tax project" if evaluation.fiscal_result is not None else "pre-tax project"
    header: tuple[str, ...] = ("Variant", "NPV", "IRR", "MIRR", "Simple payback")
    if levered:
        dscr_basis = "after tax" if evaluation.fiscal_result is not None else "pre-tax"
        header = (*header, f"Min DSCR ({dscr_basis})")
    rows: list[tuple[str, ...]] = []
    for row in result.rows:
        cells: tuple[str, ...] = (
            row.label.replace("*", "\\*"),
            _eur(row.npv_eur),
            _fraction_cell(row.irr_fraction),
            _fraction_cell(row.mirr_fraction),
            _payback_cell(row.simple_payback_years),
        )
        if levered:
            dscr = "—" if row.minimum_dscr is None else f"{row.minimum_dscr:.2f}"
            cells = (*cells, dscr)
        rows.append(cells)
    lines = [
        (
            "Each variant changes exactly one parameter from the base case and reruns "
            f"the same evaluation. The figures are {basis} metrics; paybacks are in years."
        ),
        "",
    ]
    lines.extend(_table(header, rows))
    return lines


def _monte_carlo_lines(evaluation: ScenarioEvaluation) -> list[str]:
    simulation = evaluation.monte_carlo
    block = evaluation.scenario.monte_carlo
    if simulation is None or block is None:
        return ["The scenario requests no Monte Carlo simulation."]
    distributions = block.distributions
    varied = []
    if distributions.capex is not None:
        varied.append("the capex")
    varied.extend(f"the {name} revenue" for name in distributions.revenue_by_name)
    if distributions.opex is not None:
        varied.append("the opex")
    if distributions.energy is not None:
        varied.append("the energy of year 1")
    if evaluation.fiscal_result is not None:
        basis = "after-tax equity"
    elif evaluation.financed.loan is not None:
        basis = "pre-tax equity"
    else:
        basis = "project"
    npv = simulation.npv_percentiles_eur
    irr = simulation.irr_percentiles_fraction
    rows = [
        (
            f"P{level}",
            _eur(getattr(npv, f"p{level}")),
            "—" if irr is None else _percent(getattr(irr, f"p{level}")),
        )
        for level in (5, 25, 50, 75, 95)
    ]
    lines = [
        (
            f"The simulation ran {simulation.runs} times with seed {simulation.seed}, "
            f"varying {_spoken_list(varied)}. The collected figures are the {basis} NPV "
            "and IRR."
        ),
        "",
    ]
    lines.extend(_table(("Percentile", "NPV", "IRR"), rows))
    lines.append("")
    lines.append(
        f"The mean NPV is {_eur(simulation.npv_mean_eur)} with a standard deviation "
        f"of {_eur(simulation.npv_stddev_eur)}. The NPV was negative in "
        f"{_percent(simulation.probability_npv_negative)} of runs, and a unique IRR "
        f"existed in {simulation.irr_defined_count} of {simulation.runs} runs."
    )
    return lines


def render_report(evaluation: ScenarioEvaluation, source_name: str) -> str:
    """Render the committee report as Markdown, deterministically.

    ``source_name`` is the scenario's file name, cited so a reader knows
    which document reproduces the numbers.
    """

    lines: list[str] = [f"# Investment committee report: {evaluation.scenario.asset.name}"]
    lines.append("")
    lines.append(
        f"Prepared by investlab from `{source_name}`. Every figure below is "
        "recomputable from that file alone; the Monte Carlo section states the "
        "seed that reproduces it."
    )
    lines.append("")
    lines.append("## The asset")
    lines.append("")
    lines.append(_asset_paragraph(evaluation.scenario))
    lines.append("")
    lines.append("## Assumptions")
    lines.append("")
    lines.extend(_table(("Item", "Value"), _assumption_rows(evaluation.scenario)))
    lines.append("")
    lines.append("## Funding")
    lines.append("")
    lines.append("Who pays the capex at year 0.")
    lines.append("")
    lines.extend(
        _table(("Source", "Amount", "Share of the capex"), _funding_rows(evaluation.scenario))
    )
    lines.append("")
    lines.append("## Base case")
    lines.append("")
    lines.extend(_base_case_lines(evaluation))
    lines.append("")
    if evaluation.p90 is not None:
        lines.extend(("## P90 case", "", *_p90_lines(evaluation, evaluation.p90), ""))
    lines.append("## Sensitivity")
    lines.append("")
    lines.extend(_sensitivity_lines(evaluation))
    lines.append("")
    lines.append("## Monte Carlo")
    lines.append("")
    lines.extend(_monte_carlo_lines(evaluation))
    lines.append("")
    lines.append("## Caveats")
    lines.append("")
    lines.append(
        "- Every input in this scenario is fictional; the asset, prices, and costs "
        "model no real project or market."
    )
    lines.append(
        "- The scope is a single asset on an annual grid, seen as a project and as "
        "equity; nothing finer than a year is represented."
    )
    lines.append(
        "- Inflation has no knob of its own: nominal effects enter only through the "
        "per-stream revenue and opex escalations."
    )
    lines.append("- Nothing in this report is investment advice.")
    lines.append("")
    return "\n".join(lines)
