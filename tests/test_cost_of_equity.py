"""Equity is discounted at the loan's cost of equity, the project at the asset's rate."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from typing import Any

from investlab.cli import main
from investlab.debt import Loan, evaluate_financed_project
from investlab.engine import evaluate_project
from investlab.fiscal import Fiscal, FiscalResult, evaluate_after_tax
from investlab.io import ScenarioFileError, load_scenario
from investlab.metrics import modified_internal_rate_of_return
from investlab.models import Asset, RevenueStream
from investlab.montecarlo import Distributions, MonteCarloResult, Uniform, run_monte_carlo
from investlab.report import evaluate_scenario, render_report, results_payload
from investlab.sensitivity import SensitivitySpec, SensitivityVariant, run_sensitivity

# The equity tables of docs/methodology.md for years 0 to 10: the discount
# factor at the 11% cost of equity, then the equity cash flow and the same flow
# discounted, before and after tax.
FACTORS = (
    1.000000,
    0.900901,
    0.811622,
    0.731191,
    0.658731,
    0.593451,
    0.534641,
    0.481658,
    0.433926,
    0.390925,
    0.352184,
)
PRE_TAX_TABLE = (
    (-400_000.00, -400_000.00),
    (-22_437.84, -20_214.27),
    (-20_037.84, -16_263.16),
    (-17_589.84, -12_861.54),
    (-15_092.88, -9_942.15),
    (-12_545.98, -7_445.43),
    (132_489.70, 70_834.40),
    (135_139.49, 65_091.07),
    (137_842.28, 59_813.42),
    (140_599.13, 54_963.68),
    (143_411.11, 50_507.17),
)
AFTER_TAX_TABLE = (
    (-300_000.00, -300_000.00),
    (-22_437.84, -20_214.27),
    (-20_037.84, -16_263.16),
    (-19_787.34, -14_468.33),
    (-20_511.95, -13_511.86),
    (-20_503.32, -12_167.72),
    (121_867.27, 65_155.22),
    (123_854.62, 59_655.62),
    (125_881.71, 54_623.41),
    (127_949.34, 50_018.57),
    (130_058.33, 45_804.53),
)

METHODOLOGY = Path(__file__).parents[1] / "docs" / "methodology.md"

MISSING_COST_OF_EQUITY = (
    "loan.cost_of_equity_fraction is required; the asset's discount rate does not "
    "price the risk the loan adds to equity"
)
VERSION_1_WITH_A_LOAN = (
    "a scenario with a loan needs schema_version 2, which adds "
    "loan.cost_of_equity_fraction; received 1"
)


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


def worked_loan(cost_of_equity_fraction: float = 0.11) -> Loan:
    return Loan(
        principal_eur=600_000.0,
        rate_fraction=0.06,
        tenor_years=5,
        cost_of_equity_fraction=cost_of_equity_fraction,
    )


def worked_fiscal() -> Fiscal:
    return Fiscal(tax_rate_fraction=0.25, depreciation_years=10, grant_eur=100_000.0)


def worked_document(*, levered: bool = True, schema_version: int = 2) -> dict[str, Any]:
    """The worked example as a scenario document, with fiscal rules and an optional loan."""

    data: dict[str, Any] = {
        "schema_version": schema_version,
        "asset": {
            "name": "Worked example",
            "project_life_years": 10,
            "capex_eur": 1_000_000,
            "revenues": [
                {
                    "name": "energy sales",
                    "year_one_amount_eur": 150_000,
                    "escalation_fraction_per_year": 0.02,
                }
            ],
            "fixed_opex_eur": 30_000,
            "opex_escalation_fraction_per_year": 0.02,
            "discount_rate_fraction": 0.08,
        },
        "fiscal": {"tax_rate_fraction": 0.25, "depreciation_years": 10, "grant_eur": 100_000},
    }
    if levered:
        data["loan"] = {
            "principal_eur": 600_000,
            "rate_fraction": 0.06,
            "tenor_years": 5,
            "cost_of_equity_fraction": 0.11,
        }
    return data


class EquityViewTests(unittest.TestCase):
    """Assert the exact digits published in docs/methodology.md."""

    def assert_table(
        self, flows: tuple[float, ...], table: tuple[tuple[float, float], ...]
    ) -> None:
        for year, (flow, factor, (expected_flow, expected_discounted)) in enumerate(
            zip(flows, FACTORS, table, strict=True)
        ):
            with self.subTest(year=year):
                self.assertAlmostEqual(flow, expected_flow, places=2)
                self.assertAlmostEqual(1 / 1.11**year, factor, places=6)
                self.assertAlmostEqual(flow / 1.11**year, expected_discounted, places=2)

    def test_the_pre_tax_equity_table_matches_the_docs(self) -> None:
        result = evaluate_financed_project(worked_asset(), worked_loan())
        self.assert_table(result.equity_cash_flows_eur, PRE_TAX_TABLE)
        self.assertAlmostEqual(result.equity_npv_eur, -165_516.81, places=2)

    def test_the_after_tax_equity_table_matches_the_docs(self) -> None:
        result = evaluate_after_tax(worked_asset(), worked_fiscal(), worked_loan())
        self.assert_table(result.after_tax_equity_cash_flows_eur, AFTER_TAX_TABLE)
        self.assertAlmostEqual(result.after_tax_equity_npv_eur, -101_368.00, places=2)
        # The rounded column adds up a cent higher, as the docs say.
        self.assertAlmostEqual(sum(cell for _, cell in AFTER_TAX_TABLE), -101_367.99, places=2)

    def test_the_spot_check_reaches_the_same_npv_by_another_route(self) -> None:
        result = evaluate_financed_project(worked_asset(), worked_loan())
        project = sum(flow / 1.11**year for year, flow in enumerate(result.project.cash_flows_eur))
        payments = sum(row.payment_eur / 1.11**row.year for row in result.amortization)
        self.assertAlmostEqual(project, -239_081.22, places=2)
        self.assertAlmostEqual(payments, 526_435.59, places=2)
        self.assertAlmostEqual(payments / 142_437.84, 3.695897, places=6)
        self.assertAlmostEqual(result.equity_npv_eur, project + 600_000.0 - payments, places=6)

    def test_the_project_rate_as_cost_of_equity_gives_the_old_npvs_back(self) -> None:
        result = evaluate_after_tax(worked_asset(), worked_fiscal(), worked_loan(0.08))
        self.assertAlmostEqual(result.financed.equity_npv_eur, -97_973.55, places=2)
        self.assertAlmostEqual(result.after_tax_equity_npv_eur, -41_370.23, places=2)
        priced = evaluate_financed_project(worked_asset(), worked_loan())
        self.assertAlmostEqual(
            result.financed.equity_npv_eur - priced.equity_npv_eur, 67_543.26, places=2
        )

    def test_the_grant_and_the_taxes_bridge_the_two_equity_npvs(self) -> None:
        result = evaluate_after_tax(worked_asset(), worked_fiscal(), worked_loan())
        # The one tax column, at the rate of each view.
        at_the_project_rate = sum(row.tax_eur / 1.08**row.year for row in result.rows)
        self.assertAlmostEqual(at_the_project_rate, 43_396.68, places=2)
        taxes = sum(row.tax_eur / 1.11**row.year for row in result.rows)
        self.assertAlmostEqual(taxes, 35_851.19, places=2)
        self.assertAlmostEqual(
            result.after_tax_equity_npv_eur,
            result.financed.equity_npv_eur + 100_000.0 - taxes,
            places=6,
        )

    def test_the_result_names_the_rate_behind_the_equity_npv(self) -> None:
        levered = evaluate_financed_project(worked_asset(), worked_loan())
        self.assertEqual(levered.equity_discount_rate_fraction, 0.11)
        unlevered = evaluate_financed_project(worked_asset())
        self.assertEqual(unlevered.equity_discount_rate_fraction, 0.08)

    def test_the_project_rate_never_reaches_the_equity_view(self) -> None:
        base = evaluate_after_tax(worked_asset(), worked_fiscal(), worked_loan())
        moved = evaluate_after_tax(
            replace(worked_asset(), discount_rate_fraction=0.10), worked_fiscal(), worked_loan()
        )
        self.assertEqual(moved.financed.equity_npv_eur, base.financed.equity_npv_eur)
        self.assertEqual(moved.after_tax_equity_npv_eur, base.after_tax_equity_npv_eur)
        self.assertNotEqual(moved.after_tax_npv_eur, base.after_tax_npv_eur)

    def test_a_zero_cost_of_equity_is_a_rate_and_not_a_missing_one(self) -> None:
        result = evaluate_after_tax(worked_asset(), worked_fiscal(), worked_loan(0.0))
        self.assertAlmostEqual(
            result.financed.equity_npv_eur, sum(result.financed.equity_cash_flows_eur), places=6
        )
        self.assertAlmostEqual(
            result.after_tax_equity_npv_eur, sum(result.after_tax_equity_cash_flows_eur), places=6
        )

    def test_the_equity_irr_does_not_depend_on_the_cost_of_equity(self) -> None:
        for cost_of_equity in (0.0, 0.11, 1.0):
            result = evaluate_after_tax(
                worked_asset(), worked_fiscal(), worked_loan(cost_of_equity)
            )
            assert result.financed.equity_irr_fraction is not None
            assert result.after_tax_equity_irr_fraction is not None
            self.assertAlmostEqual(result.financed.equity_irr_fraction, 0.047013, places=6)
            self.assertAlmostEqual(result.after_tax_equity_irr_fraction, 0.063145, places=6)


class ProjectViewTests(unittest.TestCase):
    """The project view keeps its published numbers, whatever equity costs."""

    def assert_published_project_view(self, result: FiscalResult) -> None:
        project = result.financed.project
        self.assertEqual(project, evaluate_project(worked_asset()))
        self.assertAlmostEqual(project.npv_eur, -129_260.554706, places=6)
        self.assertAlmostEqual(result.after_tax_npv_eur, -72_657.234301, places=6)
        assert project.irr_fraction is not None
        assert result.after_tax_irr_fraction is not None
        assert result.after_tax_simple_payback_years is not None
        self.assertAlmostEqual(project.irr_fraction, 0.051310, places=6)
        self.assertAlmostEqual(result.after_tax_irr_fraction, 0.061952, places=6)
        self.assertAlmostEqual(result.after_tax_simple_payback_years, 7.3604, places=4)
        self.assertIsNone(result.after_tax_discounted_payback_years)
        assert result.financed.minimum_dscr_row is not None
        self.assertAlmostEqual(result.financed.minimum_dscr_row.dscr, 0.8425, places=4)
        cover = [round(row.dscr, 4) for row in result.after_tax_dscr_rows]
        self.assertEqual(cover, [0.8425, 0.8593, 0.8611, 0.8560, 0.8561])
        mirr = modified_internal_rate_of_return(result.after_tax_cash_flows_eur, 0.08, 0.08)
        assert mirr is not None
        self.assertAlmostEqual(mirr, 0.070947, places=6)

    def test_the_project_view_does_not_depend_on_the_cost_of_equity(self) -> None:
        for cost_of_equity in (0.0, 0.08, 0.11, 1.0):
            with self.subTest(cost_of_equity=cost_of_equity):
                self.assert_published_project_view(
                    evaluate_after_tax(
                        worked_asset(), worked_fiscal(), worked_loan(cost_of_equity)
                    )
                )

    def test_the_loan_reaches_the_project_view_through_the_tax_alone(self) -> None:
        unlevered = evaluate_after_tax(worked_asset(), worked_fiscal())
        levered = evaluate_after_tax(worked_asset(), worked_fiscal(), worked_loan())
        self.assertEqual(levered.financed.project, unlevered.financed.project)
        self.assertAlmostEqual(sum(row.tax_eur for row in unlevered.rows), 103_491.63, places=2)
        self.assertAlmostEqual(sum(row.tax_eur for row in levered.rows), 75_444.33, places=2)
        self.assertAlmostEqual(unlevered.after_tax_npv_eur, -95_968.58, places=2)
        self.assertAlmostEqual(levered.after_tax_npv_eur, -72_657.23, places=2)

    def test_the_sensitivity_rows_do_not_depend_on_the_cost_of_equity(self) -> None:
        spec = SensitivitySpec(
            variants=(
                SensitivityVariant(parameter="discount_rate", mode="absolute", value=0.06),
                SensitivityVariant(parameter="loan_rate", mode="multiplier", value=1.2),
            )
        )
        first, second = (
            run_sensitivity(worked_asset(), spec, worked_loan(cost), worked_fiscal())
            for cost in (0.11, 0.30)
        )
        self.assertEqual(first, second)

    def test_without_a_loan_the_equity_view_is_the_project_view(self) -> None:
        financed = evaluate_financed_project(worked_asset())
        self.assertEqual(financed.equity_npv_eur, financed.project.npv_eur)
        taxed = evaluate_after_tax(worked_asset(), worked_fiscal())
        self.assertEqual(taxed.after_tax_equity_npv_eur, taxed.after_tax_npv_eur)


class MonteCarloRateTests(unittest.TestCase):
    def simulate(self, loan: Loan, *, fiscal: Fiscal | None, low: float) -> MonteCarloResult:
        distributions = Distributions(revenue_by_name={"energy sales": Uniform(low, 1.0)})
        return run_monte_carlo(
            worked_asset(), distributions, runs=10, seed=5, loan=loan, fiscal=fiscal
        )

    def test_every_collected_equity_npv_is_at_the_cost_of_equity(self) -> None:
        pre_tax = self.simulate(worked_loan(), fiscal=None, low=1.0)
        self.assertAlmostEqual(pre_tax.npv_percentiles_eur.p50, -165_516.81, places=2)
        after_tax = self.simulate(worked_loan(), fiscal=worked_fiscal(), low=1.0)
        self.assertAlmostEqual(after_tax.npv_percentiles_eur.p50, -101_368.00, places=2)

    def test_the_cost_of_equity_moves_the_npvs_and_not_the_draws(self) -> None:
        first = self.simulate(worked_loan(0.11), fiscal=worked_fiscal(), low=0.9)
        second = self.simulate(worked_loan(0.15), fiscal=worked_fiscal(), low=0.9)
        self.assertEqual(first.irr_values_fraction, second.irr_values_fraction)
        for cheaper, dearer in zip(first.npv_values_eur, second.npv_values_eur, strict=True):
            self.assertNotEqual(cheaper, dearer)


class MethodologyTests(unittest.TestCase):
    """Read the published tables back and compare them with the model."""

    def table(self, header: str) -> list[list[str]]:
        """Return the cells of the one table that has this header line."""

        lines = METHODOLOGY.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines.count(header), 1, header)
        rows = []
        for line in lines[lines.index(header) + 2 :]:
            if not line.startswith("|"):
                break
            rows.append([cell.strip() for cell in line.strip("|").split("|")])
        return rows

    def test_the_published_equity_tables_hold_these_numbers(self) -> None:
        for header, table in (
            (
                "| Year | Project flow | Loan | Equity flow | 1/1.11^t | Discounted |",
                PRE_TAX_TABLE,
            ),
            (
                "| Year | Equity flow | Grant or tax | After-tax flow | 1/1.11^t | Discounted |",
                AFTER_TAX_TABLE,
            ),
        ):
            with self.subTest(header=header):
                published = [[row[0], *row[3:]] for row in self.table(header)]
                self.assertEqual(
                    published,
                    [
                        [str(year), f"{flow:,.2f}", f"{factor:.6f}", f"{discounted:,.2f}"]
                        for year, (factor, (flow, discounted)) in enumerate(
                            zip(FACTORS, table, strict=True)
                        )
                    ],
                )

    def test_each_view_states_the_flows_taxes_and_rate_behind_its_npv(self) -> None:
        result = evaluate_after_tax(worked_asset(), worked_fiscal(), worked_loan())
        financed = result.financed
        rates = {"The asset's discount rate": 0.08, "The loan's cost of equity": 0.11}
        npvs = {
            "Project, pre-tax": (financed.project.cash_flows_eur, financed.project.npv_eur),
            "Project, after tax": (result.after_tax_cash_flows_eur, result.after_tax_npv_eur),
            "Equity, pre-tax": (financed.equity_cash_flows_eur, financed.equity_npv_eur),
            "Equity, after tax": (
                result.after_tax_equity_cash_flows_eur,
                result.after_tax_equity_npv_eur,
            ),
        }
        rows = self.table("| View | Cash flows | Taxes | Rate |")
        self.assertEqual([row[0] for row in rows], list(npvs))
        for view, cash_flows, taxes, rate in rows:
            with self.subTest(view=view):
                flows, npv = npvs[view]
                at_the_rate = sum(
                    flow / (1 + rates[rate]) ** year for year, flow in enumerate(flows)
                )
                self.assertAlmostEqual(npv, at_the_rate, places=6)
                self.assertTrue(cash_flows)
                self.assertEqual(taxes == "None", view.endswith("pre-tax"))


class CostOfEquityValidationTests(unittest.TestCase):
    def test_a_loan_needs_a_cost_of_equity(self) -> None:
        with self.assertRaisesRegex(TypeError, "cost_of_equity_fraction"):
            Loan(principal_eur=600_000.0, rate_fraction=0.06, tenor_years=5)  # type: ignore[call-arg]

    def test_the_bounds_are_those_of_every_other_rate(self) -> None:
        for accepted in (0.0, 1.0):
            self.assertEqual(worked_loan(accepted).cost_of_equity_fraction, accepted)
        for rejected in (-0.01, 1.01, 11.0):
            with self.assertRaisesRegex(
                ValueError, "cost_of_equity_fraction must be a fraction between zero and 1"
            ):
                worked_loan(rejected)
        for rejected in (float("nan"), float("inf")):
            with self.assertRaisesRegex(ValueError, "cost_of_equity_fraction must be finite"):
                worked_loan(rejected)


class ScenarioDocumentTestCase(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def write(self, data: dict[str, Any]) -> Path:
        path = self.directory / "scenario.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path


class ScenarioTests(ScenarioDocumentTestCase):
    def assert_refused(self, data: dict[str, Any], message: str) -> None:
        with self.assertRaisesRegex(ScenarioFileError, f"^{re.escape(message)}$"):
            load_scenario(self.write(data))

    def test_the_cost_of_equity_loads_with_the_loan(self) -> None:
        scenario = load_scenario(self.write(worked_document()))
        self.assertEqual(scenario.loan, worked_loan())

    def test_a_loan_without_a_cost_of_equity_is_refused_by_name(self) -> None:
        data = worked_document()
        del data["loan"]["cost_of_equity_fraction"]
        self.assert_refused(data, MISSING_COST_OF_EQUITY)

    def test_a_null_cost_of_equity_is_not_a_missing_one(self) -> None:
        data = worked_document()
        data["loan"]["cost_of_equity_fraction"] = None
        self.assert_refused(data, "loan.cost_of_equity_fraction must be a JSON number")

    def test_a_percentage_written_as_a_whole_number_is_refused(self) -> None:
        data = worked_document()
        data["loan"]["cost_of_equity_fraction"] = 11
        self.assert_refused(
            data, "loan: cost_of_equity_fraction must be a fraction between zero and 1"
        )

    def test_a_version_1_scenario_with_a_loan_is_told_what_to_add(self) -> None:
        old = worked_document(schema_version=1)
        self.assert_refused(old, VERSION_1_WITH_A_LOAN)
        del old["loan"]["cost_of_equity_fraction"]
        self.assert_refused(old, VERSION_1_WITH_A_LOAN)

    def test_a_version_1_scenario_without_a_loan_still_loads_unchanged(self) -> None:
        old = load_scenario(self.write(worked_document(levered=False, schema_version=1)))
        new = load_scenario(self.write(worked_document(levered=False)))
        self.assertEqual(old, new)

    def test_any_other_version_is_refused(self) -> None:
        for version in (0, 3, "2", None):
            data = worked_document(levered=False)
            data["schema_version"] = version
            self.assert_refused(data, f"schema_version must be 2; received {version!r}")

    def test_both_commands_refuse_a_levered_scenario_without_one(self) -> None:
        data = worked_document()
        del data["loan"]["cost_of_equity_fraction"]
        path = self.write(data)
        output = self.directory / "results"
        for argv in (
            ["validate", "--scenario", str(path)],
            ["run", "--scenario", str(path), "--output", str(output)],
        ):
            with self.subTest(command=argv[0]), self.assertRaises(SystemExit) as caught:
                with redirect_stdout(StringIO()):
                    main(argv)
            self.assertEqual(str(caught.exception), f"error: {MISSING_COST_OF_EQUITY}")
        self.assertFalse(output.exists())


class ArtifactTests(ScenarioDocumentTestCase):
    def evaluate(self, data: dict[str, Any]) -> tuple[dict[str, Any], str]:
        evaluation = evaluate_scenario(load_scenario(self.write(data)))
        return results_payload(evaluation), render_report(evaluation, "scenario.json")

    def test_the_results_state_the_rate_beside_the_equity_npv(self) -> None:
        payload, _ = self.evaluate(worked_document())
        self.assertEqual(payload["schema_version"], 2)
        equity = payload["base"]["equity"]
        self.assertEqual(equity["cost_of_equity_fraction"], 0.11)
        self.assertAlmostEqual(equity["npv_eur"], -165_516.81, places=2)
        self.assertAlmostEqual(
            payload["base"]["after_tax"]["equity_npv_eur"], -101_368.00, places=2
        )

    def test_the_report_separates_the_two_rates(self) -> None:
        _, report = self.evaluate(worked_document())
        self.assertIn("| Discount rate | 8.00% |", report)
        self.assertIn("| Cost of equity | 11.00% |", report)
        self.assertIn("| Equity NPV (pre-tax) | -165,517 EUR |", report)
        self.assertIn("| Equity NPV (after tax) | -101,368 EUR |", report)
        self.assertIn(
            "The after-tax project NPV is -72,657 EUR at the 8.00% discount rate", report
        )
        self.assertIn(
            "Every equity NPV in this report is discounted at the 11.00% cost of equity instead.",
            report,
        )

    def test_an_unlevered_report_never_mentions_a_cost_of_equity(self) -> None:
        payload, report = self.evaluate(worked_document(levered=False))
        self.assertNotIn("cost of equity", report.lower())
        self.assertIsNone(payload["base"]["equity"])


if __name__ == "__main__":
    unittest.main()
