from __future__ import annotations

import unittest
from dataclasses import replace

from investlab.debt import Loan
from investlab.fiscal import Fiscal
from investlab.io import MonteCarloBlock, Scenario
from investlab.models import Asset, EnergyProfile, PricedRevenue, RevenueStream
from investlab.montecarlo import Distributions, Uniform
from investlab.report import evaluate_scenario, render_report, results_payload
from investlab.sensitivity import SensitivitySpec, SensitivityVariant


def worked_asset() -> Asset:
    """The asset from the worked example in docs/methodology.md."""

    return Asset(
        name="Worked example",
        project_life_years=10,
        capex_eur=1_000_000.0,
        revenues=(
            RevenueStream(
                name="energy sales",
                year_one_amount_eur=150_000.0,
                escalation_fraction_per_year=0.02,
            ),
        ),
        fixed_opex_eur=30_000.0,
        opex_escalation_fraction_per_year=0.02,
        discount_rate_fraction=0.08,
    )


def scenario_with(
    loan: Loan | None = None,
    fiscal: Fiscal | None = None,
    sensitivity: SensitivitySpec | None = None,
    monte_carlo: MonteCarloBlock | None = None,
) -> Scenario:
    return Scenario(
        asset=worked_asset(),
        loan=loan,
        fiscal=fiscal,
        sensitivity=sensitivity,
        monte_carlo=monte_carlo,
    )


class RevenueYearsTests(unittest.TestCase):
    def test_the_report_shows_the_years_of_each_revenue(self) -> None:
        contract = replace(worked_asset().revenues[0], name="contract", last_year=6)
        market = RevenueStream(name="market", year_one_amount_eur=105_000.0, first_year=7)
        fees = RevenueStream(name="fees", year_one_amount_eur=1_000.0)
        asset = replace(worked_asset(), revenues=(contract, market, fees))
        evaluation = evaluate_scenario(replace(scenario_with(), asset=asset))
        report = render_report(evaluation, source_name="scenario.json")
        self.assertIn("| Revenue years, contract | 1 to 6 |", report)
        self.assertIn("| Revenue years, market | 7 to 10 |", report)
        self.assertIn("| Revenue years, fees | 1 to 10 |", report)


class PricedRevenueReportTests(unittest.TestCase):
    ENERGY = EnergyProfile(year_one_energy_mwh=2_000.0, degradation_fraction_per_year=0.005)

    def report(self, *revenues: RevenueStream | PricedRevenue) -> str:
        asset = replace(worked_asset(), revenues=revenues, energy=self.ENERGY)
        evaluation = evaluate_scenario(replace(scenario_with(), asset=asset))
        return render_report(evaluation, source_name="scenario.json")

    def test_the_report_shows_a_price_and_which_revenues_follow_the_energy(self) -> None:
        sales = PricedRevenue("sales", 75.0, 0.02, last_year=6)
        fees = RevenueStream("fees", 1_000.0)
        report = self.report(sales, fees)
        self.assertIn("| Price, sales (year 1) | 75.00 EUR/MWh |", report)
        self.assertIn("| Price escalation, sales | 2.00% per year |", report)
        self.assertIn("| Revenue years, sales | 1 to 6 |", report)
        self.assertIn("| Revenue, fees (year 1) | 1,000 EUR |", report)
        self.assertIn("| Revenues that follow the energy | sales |", report)

    def test_the_report_says_that_the_energy_varies(self) -> None:
        sales = PricedRevenue("sales", 75.0, 0.02)
        asset = replace(worked_asset(), revenues=(sales,), energy=self.ENERGY)
        block = MonteCarloBlock(Distributions(energy=Uniform(0.8, 1.2)), runs=10, seed=1)
        scenario = replace(scenario_with(monte_carlo=block), asset=asset)
        report = render_report(evaluate_scenario(scenario), source_name="scenario.json")
        self.assertIn("varying the energy of year 1.", report)

    def test_the_report_says_when_no_revenue_follows_the_energy(self) -> None:
        report = self.report(RevenueStream("fees", 1_000.0))
        self.assertIn("| Revenues that follow the energy | none |", report)


class P90Tests(unittest.TestCase):
    """The same case on the yield that is exceeded with a probability of 90%."""

    def setUp(self) -> None:
        sales = PricedRevenue("sales", 90.0, 0.02)
        asset = replace(worked_asset(), revenues=(sales,), energy=EnergyProfile(2_000.0, 0.005))
        loan = Loan(
            principal_eur=500_000.0,
            rate_fraction=0.05,
            tenor_years=8,
            cost_of_equity_fraction=0.11,
        )
        fiscal = Fiscal(tax_rate_fraction=0.25, depreciation_years=10)
        low = EnergyProfile(1_800.0, 0.005)
        self.both = replace(scenario_with(loan, fiscal), asset=asset, p90_energy=low)
        self.alone = replace(scenario_with(loan, fiscal), asset=replace(asset, energy=low))

    def test_the_results_have_both_cases(self) -> None:
        payload = results_payload(evaluate_scenario(self.both))
        alone = results_payload(evaluate_scenario(self.alone))["base"]
        del alone["funding"]
        self.assertEqual(payload["p90"], {"year_one_energy_mwh": 1_800.0, **alone})
        for part, name in (("project", "npv_eur"), ("equity", "irr_fraction")):
            self.assertLess(payload["p90"][part][name], payload["base"][part][name])
        self.assertLess(
            payload["p90"]["minimum_dscr"]["dscr"], payload["base"]["minimum_dscr"]["dscr"]
        )

    def test_the_report_sets_both_cases_side_by_side(self) -> None:
        report = render_report(evaluate_scenario(self.both), source_name="scenario.json")
        alone = render_report(evaluate_scenario(self.alone), source_name="scenario.json")
        section = report.split("## P90 case")[1].split("## Sensitivity")[0]
        self.assertIn("1,800 MWh in year 1 instead of 2,000", section)
        for metric in (
            "Project NPV (pre-tax)",
            "Equity IRR (after tax)",
            "Minimum DSCR (after tax)",
        ):
            with self.subTest(metric):
                values = [
                    text.split(f"| {metric} | ")[1].split(" |")[0] for text in (report, alone)
                ]
                self.assertNotEqual(*values)
                self.assertIn(f"| {metric} | {values[0]} | {values[1]} |", section)

    def test_a_scenario_without_a_p90_yield_has_no_such_case(self) -> None:
        evaluation = evaluate_scenario(self.alone)
        self.assertIsNone(results_payload(evaluation)["p90"])
        self.assertNotIn("P90", render_report(evaluation, source_name="scenario.json"))


class UnleveredReportTests(unittest.TestCase):
    def test_the_report_shows_the_worked_example_project_figures(self) -> None:
        evaluation = evaluate_scenario(scenario_with())
        report = render_report(evaluation, source_name="scenario.json")
        self.assertIn("# Investment committee report: Worked example", report)
        self.assertIn(
            "The case carries no debt and no fiscal rules, so every view is the project's.",
            report,
        )
        self.assertIn("| Project NPV (pre-tax) | -129,261 EUR |", report)
        self.assertIn("| Project IRR (pre-tax) | 5.13% |", report)
        self.assertIn("| MIRR (project flows) | ", report)
        self.assertIn("| Simple payback (pre-tax) | 7.78 years |", report)
        self.assertIn("| Discounted payback (pre-tax) | never |", report)
        self.assertIn(
            "The project NPV is -129,261 EUR at the 8.00% discount rate, so the "
            "case does not clear its hurdle.",
            report,
        )
        self.assertIn("The scenario requests no sensitivity variants.", report)
        self.assertIn("The scenario requests no Monte Carlo simulation.", report)
        self.assertNotIn("Minimum DSCR", report)
        self.assertNotIn("Levelized cost", report)

    def test_the_payload_leaves_absent_blocks_as_none(self) -> None:
        payload = results_payload(evaluate_scenario(scenario_with()))
        base = payload["base"]
        self.assertAlmostEqual(base["project"]["npv_eur"], -129_260.55, places=2)
        self.assertIsNone(base["equity"])
        self.assertIsNone(base["after_tax"])
        self.assertIsNone(base["minimum_dscr"])
        self.assertIsNone(base["lcoe_eur_per_mwh"])
        self.assertIsNone(payload["sensitivity"])
        self.assertIsNone(payload["monte_carlo"])


class LeveredReportTests(unittest.TestCase):
    def loan(self) -> Loan:
        return Loan(
            principal_eur=600_000.0,
            rate_fraction=0.06,
            tenor_years=5,
            cost_of_equity_fraction=0.11,
        )

    def test_the_report_shows_the_equity_view_without_fiscal_rules(self) -> None:
        spec = SensitivitySpec(
            variants=(SensitivityVariant(parameter="energy sales", mode="multiplier", value=0.8),)
        )
        evaluation = evaluate_scenario(scenario_with(loan=self.loan(), sensitivity=spec))
        report = render_report(evaluation, source_name="levered.json")
        self.assertIn(
            "The case is financed with a 600,000 EUR loan at 6.00% over 5 years, "
            "with no fiscal rules applied.",
            report,
        )
        self.assertIn("| Equity NPV (pre-tax) | -165,517 EUR |", report)
        self.assertIn("| Equity IRR (pre-tax) | 4.70% |", report)
        self.assertIn("| Minimum DSCR (pre-tax) | 0.84 (year 1) |", report)
        self.assertIn("The figures are pre-tax project metrics", report)
        self.assertIn(
            "| Variant | NPV | IRR | MIRR | Simple payback | Min DSCR (pre-tax) |", report
        )
        self.assertEqual(results_payload(evaluation)["sensitivity"]["tax_basis"], "pre_tax")
        # The -20% revenue variant never pays back, so its payback cell is a dash.
        self.assertIn("| energy sales\\*0.8 | -346,945 EUR | -0.26% | 3.49% | — | 0.63 |", report)

    def test_a_pre_tax_monte_carlo_collects_the_equity_view(self) -> None:
        block = MonteCarloBlock(
            distributions=Distributions(capex=Uniform(1.0, 1.0)), runs=10, seed=1
        )
        evaluation = evaluate_scenario(scenario_with(loan=self.loan(), monte_carlo=block))
        report = render_report(evaluation, source_name="levered.json")
        self.assertIn(
            "The simulation ran 10 times with seed 1, varying the capex. The "
            "collected figures are the pre-tax equity NPV and IRR.",
            report,
        )
        payload = results_payload(evaluation)
        monte_carlo = payload["monte_carlo"]
        self.assertEqual(monte_carlo["runs"], 10)
        self.assertEqual(monte_carlo["seed"], 1)
        self.assertEqual(len(monte_carlo["npv_values_eur"]), 10)
        # A degenerate distribution reproduces the deterministic equity NPV.
        self.assertAlmostEqual(monte_carlo["npv_percentiles_eur"]["p50"], -165_516.81, places=2)
        self.assertEqual(monte_carlo["npv_stddev_eur"], 0.0)


class TaxedReportTests(unittest.TestCase):
    def test_a_taxed_unlevered_case_names_the_fiscal_rules_and_grant(self) -> None:
        fiscal = Fiscal(tax_rate_fraction=0.25, depreciation_years=10, grant_eur=100_000.0)
        evaluation = evaluate_scenario(scenario_with(fiscal=fiscal))
        report = render_report(evaluation, source_name="taxed.json")
        self.assertIn(
            "The case carries no debt and is taxed at 25.00% with straight-line "
            "depreciation over 10 years.",
            report,
        )
        self.assertIn("| Capital grant | 100,000 EUR |", report)
        self.assertIn("| Project NPV (after tax) | ", report)
        self.assertIn("| Simple payback (after tax) | ", report)
        payload = results_payload(evaluation)
        self.assertIsNotNone(payload["base"]["after_tax"])
        self.assertIsNone(payload["base"]["equity"])

    def test_with_a_loan_the_after_tax_project_npv_is_given_without_it_too(self) -> None:
        """The interest saves tax, so the project figure depends on the loan."""
        fiscal = Fiscal(tax_rate_fraction=0.25, depreciation_years=10, grant_eur=100_000.0)
        loan = Loan(
            principal_eur=600_000.0,
            rate_fraction=0.06,
            tenor_years=5,
            cost_of_equity_fraction=0.11,
        )
        evaluation = evaluate_scenario(scenario_with(loan=loan, fiscal=fiscal))
        report = render_report(evaluation, source_name="levered.json")

        # Both figures are in docs/methodology.md, "The project view and the equity view".
        self.assertIn(
            "| Project NPV (after tax) | -72,657 EUR |\n"
            "| Project NPV (after tax, without the loan) | -95,969 EUR |\n",
            report,
        )
        self.assertIn("count the tax that the loan's interest saves", report)
        self.assertNotIn("unlevered", report)
        after_tax = results_payload(evaluation)["base"]["after_tax"]
        self.assertAlmostEqual(after_tax["npv_eur"], -72_657.23, places=2)
        self.assertAlmostEqual(after_tax["npv_without_loan_eur"], -95_968.58, places=2)

    def test_without_a_loan_there_is_one_after_tax_project_npv(self) -> None:
        fiscal = Fiscal(tax_rate_fraction=0.25, depreciation_years=10, grant_eur=100_000.0)
        evaluation = evaluate_scenario(scenario_with(fiscal=fiscal))
        report = render_report(evaluation, source_name="taxed.json")

        self.assertNotIn("without the loan", report)
        self.assertNotIn("interest saves", report)
        after_tax = results_payload(evaluation)["base"]["after_tax"]
        self.assertEqual(after_tax["npv_without_loan_eur"], after_tax["npv_eur"])

    def test_a_project_basis_monte_carlo_is_labelled_as_such(self) -> None:
        block = MonteCarloBlock(
            distributions=Distributions(opex=Uniform(1.0, 1.0)), runs=10, seed=3
        )
        evaluation = evaluate_scenario(scenario_with(monte_carlo=block))
        report = render_report(evaluation, source_name="plain.json")
        self.assertIn(
            "varying the opex. The collected figures are the project NPV and IRR.", report
        )


if __name__ == "__main__":
    unittest.main()
