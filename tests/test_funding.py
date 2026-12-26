"""At year 0 a loan, a grant and equity pay the capex, and never more than the capex."""

from __future__ import annotations

import re
import unittest
from dataclasses import replace

from investlab.debt import Loan
from investlab.fiscal import Fiscal, evaluate_after_tax
from investlab.io import Scenario
from investlab.models import Asset, RevenueStream
from investlab.montecarlo import Distributions, Uniform, run_monte_carlo
from investlab.report import evaluate_scenario, render_report, results_payload
from investlab.sensitivity import (
    SensitivitySpec,
    SensitivitySpecError,
    SensitivityVariant,
    run_sensitivity,
)

ASSET = Asset(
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
LOAN = Loan(
    principal_eur=600_000.0, rate_fraction=0.06, tenor_years=5, cost_of_equity_fraction=0.11
)


def fiscal(grant_eur: float) -> Fiscal:
    return Fiscal(tax_rate_fraction=0.25, depreciation_years=10, grant_eur=grant_eur)


class LimitTests(unittest.TestCase):
    def test_a_loan_and_a_grant_above_the_capex_are_refused(self) -> None:
        message = (
            "loan principal_eur (600,000.00) and grant_eur (400,000.01) must not add up to "
            "more than the asset capex_eur (1,000,000.00)"
        )
        with self.assertRaisesRegex(ValueError, re.escape(message)):
            evaluate_after_tax(ASSET, fiscal(400_000.01), LOAN)

    def test_a_loan_and_a_grant_may_pay_the_whole_capex(self) -> None:
        result = evaluate_after_tax(ASSET, fiscal(400_000.0), LOAN)
        self.assertEqual(result.after_tax_equity_cash_flows_eur[0], 0.0)

    def test_amounts_in_cents_that_add_up_to_the_capex_are_accepted(self) -> None:
        loan, grant, capex = 523_292.52, 580_950.12, 1_104_242.64
        self.assertGreater(loan + grant, capex, "a float holds no exact cents")

        result = evaluate_after_tax(
            replace(ASSET, capex_eur=capex), fiscal(grant), replace(LOAN, principal_eur=loan)
        )

        self.assertAlmostEqual(result.after_tax_equity_cash_flows_eur[0], 0.0, places=6)

    def test_a_variant_that_crosses_the_limit_is_refused_by_its_label(self) -> None:
        # The capex falls to 650,000: above the loan, below the loan and the grant together.
        variant = SensitivityVariant(parameter="capex_eur", mode="multiplier", value=0.65)
        message = "variant 'capex_eur*0.65' produces an invalid evaluation: loan principal_eur"
        with self.assertRaisesRegex(SensitivitySpecError, re.escape(message)):
            run_sensitivity(
                ASSET, SensitivitySpec(variants=(variant,)), loan=LOAN, fiscal=fiscal(100_000.0)
            )

    def test_a_draw_that_crosses_the_limit_is_refused(self) -> None:
        capex_between_the_two = Distributions(capex=Uniform(0.61, 0.69))
        with self.assertRaisesRegex(ValueError, "must not add up to more than the asset capex"):
            run_monte_carlo(
                ASSET, capex_between_the_two, 10, 1, loan=LOAN, fiscal=fiscal(100_000.0)
            )


class FundingTableTests(unittest.TestCase):
    def scenario(self, loan: Loan | None, rules: Fiscal | None) -> Scenario:
        return Scenario(
            asset=ASSET, loan=loan, fiscal=rules, energy=None, sensitivity=None, monte_carlo=None
        )

    def funding_table(self, scenario: Scenario) -> list[str]:
        report = render_report(evaluate_scenario(scenario), "case.json")
        section = report.split("## Funding\n")[1].split("\n## ")[0]
        return [line for line in section.splitlines() if line.startswith("|")][2:]

    def test_the_report_shows_who_pays_the_capex(self) -> None:
        self.assertEqual(
            self.funding_table(self.scenario(LOAN, fiscal(100_000.0))),
            [
                "| Loan | 600,000 EUR | 60.00% |",
                "| Grant | 100,000 EUR | 10.00% |",
                "| Equity | 300,000 EUR | 30.00% |",
                "| Capex | 1,000,000 EUR | 100.00% |",
            ],
        )

    def test_a_source_that_the_case_does_not_have_is_left_out(self) -> None:
        self.assertEqual(
            self.funding_table(self.scenario(None, fiscal(0.0))),
            ["| Equity | 1,000,000 EUR | 100.00% |", "| Capex | 1,000,000 EUR | 100.00% |"],
        )

    def test_the_results_hold_the_amounts_and_equity_pays_its_own_at_year_0(self) -> None:
        evaluation = evaluate_scenario(self.scenario(LOAN, fiscal(100_000.0)))

        funding = results_payload(evaluation)["base"]["funding"]

        self.assertEqual(
            funding, {"loan_eur": 600_000.0, "grant_eur": 100_000.0, "equity_eur": 300_000.0}
        )
        taxed = evaluation.fiscal_result
        assert taxed is not None
        self.assertEqual(taxed.after_tax_equity_cash_flows_eur[0], -funding["equity_eur"])


if __name__ == "__main__":
    unittest.main()
