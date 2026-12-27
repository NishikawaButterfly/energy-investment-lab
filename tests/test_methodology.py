"""Read docs/methodology.md back and compare every figure in it with the model.

The other modules check the model against figures typed into the tests. This one
checks the document, so a digit that is copied wrong into it fails here.
"""

from __future__ import annotations

import re
import unittest
from dataclasses import replace
from pathlib import Path

from investlab.debt import FinancedResult, Loan, evaluate_financed_project
from investlab.engine import ProjectResult, evaluate_project
from investlab.fiscal import Fiscal, FiscalResult, evaluate_after_tax
from investlab.io import load_scenario
from investlab.metrics import EnergyProfile, levelized_cost, modified_internal_rate_of_return
from investlab.models import Asset, PricedRevenue, RevenueStream
from investlab.rates import present_value
from investlab.sensitivity import (
    SensitivityRow,
    SensitivitySpec,
    SensitivityVariant,
    run_sensitivity,
)

ROOT = Path(__file__).resolve().parents[1]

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
CONTRACT_THEN_MARKET = replace(
    ASSET,
    revenues=(
        replace(ASSET.revenues[0], name="contract", last_year=6),
        replace(ASSET.revenues[0], name="market", year_one_amount_eur=105_000.0, first_year=7),
    ),
)
ENERGY = EnergyProfile(year_one_energy_mwh=2_000.0, degradation_fraction_per_year=0.005)
SALES = PricedRevenue("energy sales", 75.0, 0.02)
P90_ENERGY = replace(ENERGY, year_one_energy_mwh=1_800.0)
SOLD_PER_MWH = replace(ASSET, revenues=(SALES,), energy=ENERGY)
LOAN = Loan(
    principal_eur=600_000.0, rate_fraction=0.06, tenor_years=5, cost_of_equity_fraction=0.11
)
FISCAL = Fiscal(tax_rate_fraction=0.25, depreciation_years=10, grant_eur=100_000.0)
FINANCE_RATE, REINVESTMENT_RATE = 0.06, 0.04
SENSITIVITIES = SensitivitySpec(
    variants=(
        SensitivityVariant(parameter="capex_eur", mode="multiplier", value=0.8),
        SensitivityVariant(parameter="capex_eur", mode="multiplier", value=1.2),
        SensitivityVariant(parameter="energy sales", mode="multiplier", value=0.8),
        SensitivityVariant(parameter="energy sales", mode="multiplier", value=1.2),
        SensitivityVariant(parameter="discount_rate", mode="absolute", value=0.06),
    )
)

YEARS = range(1, ASSET.project_life_years + 1)
# A figure is a number with decimals, with a thousands separator or in percent.
# What is left are counts: years, runs, ranks and the numbers of issues.
FIGURE = re.compile(r"\d[\d,]*\.\d+%?|\d{1,3}(?:,\d{3})+|\d+%")


def money(value: float) -> str:
    return f"{value + 0.0:,.2f}"  # Adding zero turns -0.0 into 0.0.


def whole(value: float) -> str:
    return f"{value:,.0f}"


def factor(value: float) -> str:
    return f"{value:.6f}"


def percent(fraction: float | None, places: int = 4) -> str:
    assert fraction is not None
    return f"{fraction * 100:.{places}f}%"


def years(value: float | None) -> str:
    assert value is not None
    return f"{value:.4f}"


class WorkedExample:
    """The one example of the document, evaluated as each of its sections does."""

    def __init__(self) -> None:
        self.taxed: FiscalResult = evaluate_after_tax(ASSET, FISCAL, LOAN)
        self.untaxed: FinancedResult = self.taxed.financed
        self.project: ProjectResult = self.untaxed.project
        self.contract = evaluate_project(CONTRACT_THEN_MARKET)
        self.sold = evaluate_project(SOLD_PER_MWH)
        self.sold_p90 = evaluate_project(replace(SOLD_PER_MWH, energy=P90_ENERGY))
        self.mirr = modified_internal_rate_of_return(
            self.project.cash_flows_eur, FINANCE_RATE, REINVESTMENT_RATE
        )
        self.compounded = [
            row.net_cash_flow_eur * (1 + REINVESTMENT_RATE) ** (len(YEARS) - row.year)
            for row in self.project.rows[1:]
        ]
        self.opex = [row.opex_eur * row.discount_factor for row in self.project.rows[1:]]
        self.energy = [
            ENERGY.energy_in_year(row.year) * row.discount_factor for row in self.project.rows[1:]
        ]
        self.sensitivities = run_sensitivity(ASSET, SENSITIVITIES)

    def at_the_cost_of_equity(self, flows: tuple[float, ...]) -> list[float]:
        return [flow / (1 + LOAN.cost_of_equity_fraction) ** t for t, flow in enumerate(flows)]

    def tables(self) -> dict[str, list[list[str]]]:
        """Return the rows that belong under each header line of the document."""

        project, untaxed, taxed = self.project, self.untaxed, self.taxed
        equity_factors = [1 / (1 + LOAN.cost_of_equity_fraction) ** t for t in range(11)]
        payments = [row.payment_eur for row in untaxed.amortization]
        loan_flows = [LOAN.principal_eur, *(-payment for payment in payments)]
        loan_flows += [0.0] * (len(project.rows) - len(loan_flows))
        taxes = [FISCAL.grant_eur, *(-row.tax_eur for row in taxed.rows)]
        return {
            "| Year | Revenue | Opex | Net flow | Factor | Discounted | Cumulative | "
            "Cum. discounted |": [
                [
                    str(row.year),
                    money(row.revenue_eur),
                    money(row.opex_eur),
                    money(row.net_cash_flow_eur),
                    factor(row.discount_factor),
                    money(row.discounted_cash_flow_eur),
                    money(row.cumulative_cash_flow_eur),
                    money(row.cumulative_discounted_cash_flow_eur),
                ]
                for row in project.rows
            ],
            "| Year | Contract | Market | Opex | Net flow | Discounted |": [
                [
                    str(row.year),
                    *(money(s.amount_in_year(row.year)) for s in CONTRACT_THEN_MARKET.revenues),
                    money(row.opex_eur),
                    money(row.net_cash_flow_eur),
                    money(row.discounted_cash_flow_eur),
                ]
                for row in self.contract.rows[5:]
            ],
            "| Year | Net flow | 1.04^(10-t) | Future value |": [
                [
                    str(row.year),
                    money(row.net_cash_flow_eur),
                    factor(compounded / row.net_cash_flow_eur),
                    money(compounded),
                ]
                for row, compounded in zip(project.rows[1:], self.compounded, strict=True)
            ],
            "| Year | Opening | Interest | Principal | Payment | Closing |": [
                [
                    str(row.year),
                    money(row.opening_balance_eur),
                    money(row.interest_eur),
                    money(row.principal_eur),
                    money(row.payment_eur),
                    money(row.closing_balance_eur),
                ]
                for row in untaxed.amortization
            ],
            "| Year | Project flow | Loan | Equity flow | 1/1.11^t | Discounted |": [
                [str(year), money(net), money(loan), money(equity), factor(at_11), money(present)]
                for year, (net, loan, equity, at_11, present) in enumerate(
                    zip(
                        project.cash_flows_eur,
                        loan_flows,
                        untaxed.equity_cash_flows_eur,
                        equity_factors,
                        self.at_the_cost_of_equity(untaxed.equity_cash_flows_eur),
                        strict=True,
                    )
                )
            ],
            "| Year | Opex | Energy (MWh) | Factor | Disc. opex | Disc. energy |": [
                [
                    str(row.year),
                    money(row.opex_eur),
                    money(ENERGY.energy_in_year(row.year)),
                    factor(row.discount_factor),
                    money(opex),
                    money(energy),
                ]
                for row, opex, energy in zip(project.rows[1:], self.opex, self.energy, strict=True)
            ],
            "| Year | Energy (MWh) | Price | Revenue | Opex | Net flow | Discounted |": [
                [
                    str(row.year),
                    money(ENERGY.energy_in_year(row.year)),
                    money(SALES.price_in_year(row.year)),
                    money(row.revenue_eur),
                    money(row.opex_eur),
                    money(row.net_cash_flow_eur),
                    money(row.discounted_cash_flow_eur),
                ]
                for row in self.sold.rows[1:]
            ],
            "| Year | Net flow | Depreciation | Interest | Taxable | Loss used | Taxed base | "
            "Tax | Carryforward |": [
                [
                    str(row.year),
                    money(row.operating_result_eur),
                    money(row.depreciation_eur),
                    money(row.interest_eur),
                    money(row.taxable_result_eur),
                    money(row.loss_used_eur),
                    money(row.taxable_base_eur),
                    money(row.tax_eur),
                    money(row.loss_carryforward_eur),
                ]
                for row in taxed.rows
            ],
            "| Year | Equity flow | Grant or tax | After-tax flow | 1/1.11^t | Discounted |": [
                [str(year), money(before), money(tax), money(after), factor(at_11), money(present)]
                for year, (before, tax, after, at_11, present) in enumerate(
                    zip(
                        untaxed.equity_cash_flows_eur,
                        taxes,
                        taxed.after_tax_equity_cash_flows_eur,
                        equity_factors,
                        self.at_the_cost_of_equity(taxed.after_tax_equity_cash_flows_eur),
                        strict=True,
                    )
                )
            ],
            "| Year | Net flow | Tax | CFADS | DSCR |": [
                [
                    str(row.year),
                    money(row.operating_result_eur),
                    money(row.tax_eur),
                    money(cover.cfads_eur),
                    f"{cover.dscr:.4f}",
                ]
                for row, cover in zip(taxed.rows, taxed.after_tax_dscr_rows, strict=False)
            ],
            "| Variant | NPV | IRR | MIRR | Simple payback |": [
                [
                    row.label.replace("*", r"\*"),
                    money(row.npv_eur),
                    percent(row.irr_fraction),
                    percent(row.mirr_fraction),
                    "—" if row.simple_payback_years is None else years(row.simple_payback_years),
                ]
                for row in (self.sensitivities.base, *self.sensitivities.variants)
            ],
        }

    def statements(self) -> list[str]:
        """Return every passage that holds a figure, with the figures of the model."""

        project, untaxed, taxed = self.project, self.untaxed, self.taxed
        rows, tax, loan = project.rows, taxed.rows, untaxed.amortization
        capex, payment = ASSET.capex_eur, loan[0].payment_eur
        annuity = payment / LOAN.principal_eur
        growth = (1 + LOAN.rate_fraction) ** LOAN.tenor_years
        equity = capex - LOAN.principal_eur
        project_at_11 = present_value(LOAN.cost_of_equity_fraction, project.cash_flows_eur)
        payments_at_11 = present_value(
            LOAN.cost_of_equity_fraction, [0.0] + [row.payment_eur for row in loan]
        )
        equity_at_8 = present_value(ASSET.discount_rate_fraction, untaxed.equity_cash_flows_eur)
        opex, energy = sum(self.opex), sum(self.energy)
        steady = replace(ENERGY, degradation_fraction_per_year=0.0)
        steady_energy = present_value(
            ASSET.discount_rate_fraction, [0.0] + [steady.energy_in_year(year) for year in YEARS]
        )
        base = FISCAL.depreciation_years * tax[0].depreciation_eur
        taxes = [0.0] + [row.tax_eur for row in tax]
        taxes_at_8 = present_value(ASSET.discount_rate_fraction, taxes)
        taxes_at_11 = present_value(LOAN.cost_of_equity_fraction, taxes)
        without_loan = evaluate_after_tax(ASSET, FISCAL)
        taxes_without_loan = sum(row.tax_eur for row in without_loan.rows)
        shown_equity = self.at_the_cost_of_equity(untaxed.equity_cash_flows_eur)
        shown_after_tax = self.at_the_cost_of_equity(taxed.after_tax_equity_cash_flows_eur)
        capex_down, _, sales_down, sales_up, cheaper = self.sensitivities.variants
        net = [row.net_cash_flow_eur for row in rows]
        inflows = project.npv_eur + capex
        sales = ASSET.revenues[0].year_one_amount_eur
        fifth = (sales_up.npv_eur - sales_down.npv_eur) / 2
        contract, market = CONTRACT_THEN_MARKET.revenues
        lost = 1 - market.year_one_amount_eur / contract.year_one_amount_eur
        late = sum(row.discounted_cash_flow_eur for row in project.rows[7:])
        return [
            # The worked example
            f"Capex: {whole(capex)} EUR at year 0",
            f"One revenue stream: {whole(sales)} EUR in year 1, escalating 2% per year",
            f"Fixed opex: {whole(ASSET.fixed_opex_eur)} EUR in year 1, escalating 2% per year",
            f"Discount rate: {percent(ASSET.discount_rate_fraction, 0)}",
            f"{whole(net[1])} x 1.02^(t-1)",
            f"Year 4 revenue is {whole(sales)} x 1.02³ = {whole(sales)} x {factor(1.02**3)} = "
            f"{money(rows[4].revenue_eur)}. The year-4 factor is 1/1.08⁴ = "
            f"{factor(rows[4].discount_factor)}, so the discounted flow is {money(net[4])} x "
            f"{factor(rows[4].discount_factor)} = {money(rows[4].discounted_cash_flow_eur)}.",
            f"NPV = {whole(-capex)} + {money(rows[1].discounted_cash_flow_eur)} + ... + "
            f"{money(rows[10].discounted_cash_flow_eur)} = {money(project.npv_eur)} EUR",
            "does not clear an 8% hurdle",
            f"``` IRR = {percent(project.irr_fraction)} ```",
            f"discounting the table at {percent(project.irr_fraction)} instead of 8%",
            f"Since {percent(project.irr_fraction, 2)} < 8%",
            f"The cumulative flow is {money(rows[7].cumulative_cash_flow_eur)} after year 7 and "
            f"turns positive during year 8, which brings in {money(net[8])}",
            f"simple payback = 7 + {money(-rows[7].cumulative_cash_flow_eur)} / {money(net[8])} = "
            f"{years(project.simple_payback_years)} years",
            f"still {money(rows[10].cumulative_discounted_cash_flow_eur)} at year 10",
            # A revenue that ends and another that follows it
            f"the {whole(contract.year_one_amount_eur)} EUR of the example are paid under a "
            f"contract that ends with year 6, and that the market pays {percent(lost, 0)} less "
            f"from year 7 on. That is a second stream of {whole(market.year_one_amount_eur)} EUR "
            f"in year 1, at the same {percent(market.escalation_fraction_per_year, 0)} per year.",
            f"Year 7 earns {whole(market.year_one_amount_eur)} x 1.02\N{SUPERSCRIPT SIX} = "
            f"{whole(market.year_one_amount_eur)} x {factor(1.02**6)} = "
            f"{money(self.contract.rows[7].revenue_eur)}.",
            f"The discounted net flows of the last four years are {money(late)} in the main "
            f"table, so their revenue, which is 150/120 of the net flow, is worth "
            f"{money(late * 150 / 120)}. Losing {percent(lost, 0)} of it takes "
            f"{money(late * 150 / 120 * lost)} off the NPV:",
            f"NPV = {money(project.npv_eur)} - {money(late * 150 / 120 * lost)} = "
            f"{money(self.contract.npv_eur)} EUR",
            # MIRR
            "with a 6% finance rate and a 4% reinvestment rate",
            f"|PV_negative| = {money(capex)} exactly",
            "compounds to year 10 at 4%",
            f"FV_positive = {money(sum(self.compounded))} (the cents-rounded",
            f"MIRR = ({money(sum(self.compounded))} / {money(capex)})^(1/10) - 1 = "
            f"{factor(sum(self.compounded) / capex)}^0.1 - 1 = {percent(self.mirr)}",
            f"year-8 net flow {money(net[8])} x 1.04² = {money(net[8])} x {1.04**2:.4f} = "
            f"{money(self.compounded[7])}",
            f"between the 4% reinvestment rate and the {percent(project.irr_fraction)} IRR, as it "
            "must: the interim flows now earn 4% instead of the IRR, which drags the compound "
            f"return below {percent(project.irr_fraction)} without erasing the project's own "
            "margin over 4%",
            # Debt
            f"borrows {whole(LOAN.principal_eur)} EUR at 6% over 5 years",
            f"1.06^5 = {factor(growth)} annuity factor = 0.06 / (1 - 1 / {factor(growth)}) = "
            f"{factor(annuity)} payment = {whole(LOAN.principal_eur)} * {factor(annuity)} = "
            f"{money(payment)} EUR per year",
            f"year-1 interest is {whole(LOAN.principal_eur)} x 0.06 = "
            f"{whole(loan[0].interest_eur)}, so the year-1 principal is {money(payment)} - "
            f"{whole(loan[0].interest_eur)} = "
            f"{money(loan[0].principal_eur)}",
            f"DSCR(1) = {money(net[1])} / {money(payment)} = {untaxed.dscr_rows[0].dscr:.4f} "
            f"DSCR(5) = {money(net[5])} / {money(payment)} = {untaxed.dscr_rows[4].dscr:.4f}",
            f"The minimum is year 1 at {untaxed.dscr_rows[0].dscr:.4f}. Every covered year sits "
            "below 1.0",
            # Equity
            "With a cost of equity of 11%",
            f"equity NPV = {money(shown_equity[0])} - {money(-shown_equity[1])} - ... + "
            f"{money(shown_equity[10])} = {money(untaxed.equity_npv_eur)} EUR",
            f"At 11% the project flows alone are worth {money(project_at_11)}. The loan brings in "
            f"{whole(LOAN.principal_eur)} at year 0 and costs five payments worth "
            f"{money(payment)} x {factor(payments_at_11 / payment)} = {money(payments_at_11)} "
            f"today, where {factor((1 - 1.11**-5) / 0.11)} is (1 - 1.11⁻⁵) / 0.11. So the equity "
            f"NPV is {money(project_at_11)} + {whole(LOAN.principal_eur)} - "
            f"{money(payments_at_11)} = {money(untaxed.equity_npv_eur)}.",
            "Discounted at the project's 8% the same stream would be worth "
            f"{money(equity_at_8)} EUR, {money(equity_at_8 - untaxed.equity_npv_eur)} more",
            f"equity IRR = {percent(untaxed.equity_irr_fraction)}",
            f"{percent(untaxed.equity_irr_fraction, 2)} against a required 11%",
            f"Borrowing at 6% against a project earning {percent(project.irr_fraction, 2)}",
            # Levelized cost
            f"generates {whole(ENERGY.year_one_energy_mwh)} MWh in year 1, degrading 0.5% per "
            "year. At the same 8% discount rate",
            f"year-4 energy is 2,000 x 0.995³ = 2,000 x {factor(0.995**3)} = "
            f"{money(ENERGY.energy_in_year(4))} MWh, and discounted it is "
            f"{money(ENERGY.energy_in_year(4))} x {factor(rows[4].discount_factor)} = "
            f"{money(self.energy[3])}",
            f"PV of costs = {whole(capex)} + {money(opex)} = {money(capex + opex)} EUR PV of "
            f"energy = {money(energy)} MWh LCOE = {money(capex + opex)} / {money(energy)} = "
            f"{money(levelized_cost(ASSET, ENERGY))} EUR/MWh",
            f"Without degradation the discounted energy would be {money(steady_energy)} MWh and "
            f"the LCOE {money(levelized_cost(ASSET, steady))} EUR/MWh",
            # A revenue with a price per MWh
            f"sells its energy at {whole(SALES.year_one_price_eur_per_mwh)} EUR/MWh in year 1, "
            f"and that the price grows {percent(SALES.escalation_fraction_per_year, 0)} per year.",
            f"Year 1 earns {whole(SALES.year_one_price_eur_per_mwh)} x "
            f"{whole(ENERGY.year_one_energy_mwh)} = {whole(self.sold.rows[1].revenue_eur)} EUR",
            f"each year earns 1.02 x 0.995 = {1.02 * 0.995:.4f} times the year before it, "
            f"which is {percent(1.02 * 0.995 - 1, 2)} more and not 2%",
            f"NPV = {money(self.sold.npv_eur)} EUR",
            f"{money(project.npv_eur - self.sold.npv_eur)} EUR less than for a revenue in euros "
            f"that starts at the same amount and grows "
            f"{percent(SALES.escalation_fraction_per_year, 0)} per year",
            # The P90 yield
            f"sells {whole(ENERGY.year_one_energy_mwh)} MWh in year 1 at P50 and "
            f"{whole(P90_ENERGY.year_one_energy_mwh)} MWh at P90, which is "
            f"{percent(1 - P90_ENERGY.year_one_energy_mwh / ENERGY.year_one_energy_mwh, 0)} less",
            f"is worth {money(self.sold.npv_eur)} + {money(capex + opex)} = "
            f"{money(self.sold.npv_eur + capex + opex)} EUR at P50",
            f"NPV at P90 = {money(self.sold.npv_eur)} - 10% x "
            f"{money(self.sold.npv_eur + capex + opex)} = {money(self.sold_p90.npv_eur)} EUR",
            # Taxes
            f"in the example below, {whole(capex)} - {whole(LOAN.principal_eur)} - "
            f"{whole(FISCAL.grant_eur)} = "
            f"{whole(-taxed.after_tax_equity_cash_flows_eur[0])} EUR",
            f"the same {whole(LOAN.principal_eur)} EUR loan, now with a 25% tax rate, "
            f"straight-line depreciation over 10 years, and a {whole(FISCAL.grant_eur)} EUR grant",
            f"The depreciable base is {whole(capex)} - {whole(FISCAL.grant_eur)} = {whole(base)} "
            f"EUR, so depreciation is {whole(tax[0].depreciation_eur)} per year",
            f"Year 3's tax is ({money(tax[2].taxable_result_eur)} - {money(tax[2].loss_used_eur)})"
            f" x 0.25 = {money(tax[2].taxable_base_eur)} x 0.25 = {money(tax[2].tax_eur)}.",
            f"at full precision their taxes are {tax[4].tax_eur:,.6f} and {tax[5].tax_eur:,.6f}",
            f"a taxable loss of {whole(net[1])} - {whole(tax[0].depreciation_eur)} - "
            f"{whole(tax[0].interest_eur)} = {whole(tax[0].taxable_result_eur)},",
            f"Year 2 earns {whole(net[2])} - {whole(tax[1].depreciation_eur)} - "
            f"{money(tax[1].interest_eur)} = {money(tax[1].taxable_result_eur)}, absorbed "
            f"entirely by that loss, leaving {money(tax[1].loss_carryforward_eur)} carried "
            "forward",
            f"payable in year 3: {whole(net[3])} - {whole(tax[2].depreciation_eur)} - "
            f"{money(tax[2].interest_eur)} = {money(tax[2].taxable_result_eur)}, and the "
            f"remaining {money(tax[2].loss_used_eur)} of losses leaves a taxed base of "
            f"{money(tax[2].taxable_base_eur)}, so the tax is {money(tax[2].taxable_base_eur)} x "
            f"0.25 = {money(tax[2].tax_eur)}.",
            f"taxes over the whole life add up to {money(sum(taxes))} EUR",
            f"That column is worth {money(taxes_at_8)} EUR at the project's 8% and "
            f"{money(taxes_at_11)} EUR at the 11% cost of equity",
            f"after-tax NPV = {money(project.npv_eur)} + {whole(FISCAL.grant_eur)} - "
            f"{money(taxes_at_8)} = {money(taxed.after_tax_npv_eur)} EUR after-tax equity NPV = "
            f"{money(untaxed.equity_npv_eur)} + {whole(FISCAL.grant_eur)} - {money(taxes_at_11)} "
            f"= {money(taxed.after_tax_equity_npv_eur)} EUR",
            "the last column adds up to "
            f"{money(sum(round(value, 2) for value in shown_after_tax))}, a cent above the NPV",
            f"the project now spends {whole(-taxed.after_tax_cash_flows_eur[0])}, the equity "
            f"{whole(-taxed.after_tax_equity_cash_flows_eur[0])}), so the after-tax IRR of "
            f"{percent(taxed.after_tax_irr_fraction)} and equity IRR of "
            f"{percent(taxed.after_tax_equity_irr_fraction)} both",
            f"shortens to {years(taxed.after_tax_simple_payback_years)} years — though the "
            "project still misses its 8% hurdle and equity its 11%",
            f"The debt service is the {money(payment)} EUR of the amortization table",
            f"Year 5's CFADS is {taxed.after_tax_dscr_rows[4].cfads_eur:,.3f} at full precision",
            self.larger_loan_statement(),
            # The two views
            f"Without the loan the example would pay {money(taxes_without_loan)} EUR of tax "
            f"instead of {money(sum(taxes))}, and its after-tax project NPV would be "
            f"{money(without_loan.after_tax_npv_eur)} EUR instead of "
            f"{money(taxed.after_tax_npv_eur)}.",
            f"= 8% + (8% - 6%) * {whole(LOAN.principal_eur)} / {whole(equity)} = "
            f"{percent(0.08 + (0.08 - 0.06) * LOAN.principal_eur / equity, 0)}",
            "where the 11% of the example comes from",
            # Sensitivities
            "capex ±20%, the `energy sales` stream ±20%, and the discount rate set to 6%",
            f"so ±20% of it moves the NPV by exactly ±{whole(0.2 * capex)}: "
            f"{money(project.npv_eur)} + {whole(0.2 * capex)} = {money(capex_down.npv_eur)}.",
            f"the discounted net flows of the main table sum to {money(inflows)}",
            f"present value is {sales / net[1]:.2f} x {money(inflows)} = "
            f"{money(sales / net[1] * inflows)}. Twenty percent of that is {money(fifth)}",
            "because opex is itself 20% of revenue",
            f"energy sales +20%: NPV = {money(project.npv_eur)} + {money(fifth)} = "
            f"{money(sales_up.npv_eur)} energy sales -20%: NPV = {money(project.npv_eur)} - "
            f"{money(fifth)} = {money(round(project.npv_eur, 2) - round(fifth, 2))}",
            "(the -20% case lands one cent off the full-precision "
            f"{money(sales_down.npv_eur)}, the",
            f"its MIRR drops to {percent(cheaper.mirr_fraction)} as",
            "`capex_eur*0.8` and `energy sales*1.2` share",
            f"(one is {self.ratio(sales_up, capex_down):.2f} times the other)",
            "`energy sales*0.8` never",
            # Monte Carlo, whose own tests assert these
            "the 5th percentile has rank 0.2, giving 10 + 0.2 x (20 - 10) = 12, and the 25th has "
            "rank 1.0, giving exactly 20",
            "With `Uniform(0.9, 1.1)` on revenue",
            "the deterministic -10% and +10% revenue variants",
        ]

    def larger_loan_statement(self) -> str:
        """Return the sentence on the sample scenario with a larger and shorter loan."""

        sample = load_scenario(ROOT / "sample-data" / "scenario.json")
        assert sample.loan is not None
        assert sample.fiscal is not None
        loan = replace(sample.loan, principal_eur=9_000_000.0, tenor_years=7)
        taxed = evaluate_after_tax(sample.asset, sample.fiscal, loan)
        before = evaluate_financed_project(sample.asset, loan).minimum_dscr_row
        after = taxed.after_tax_minimum_dscr_row
        assert before is not None
        assert after is not None
        return (
            f"with {whole(loan.principal_eur)} EUR at {percent(loan.rate_fraction, 0)} over "
            f"{loan.tenor_years} years has a minimum of {before.dscr:.2f} before tax, in year "
            f"{before.year}, and of {after.dscr:.2f} after it, in year {after.year}."
        )

    def ratio(self, first: SensitivityRow, second: SensitivityRow) -> float:
        """Return how many times the NPV of one variant is the NPV of the other."""

        return first.npv_eur / second.npv_eur


def normalized(text: str) -> str:
    """Return the text on one line, with the signs of a keyboard."""

    plain = text.replace("\N{MINUS SIGN}", "-").replace("\N{MULTIPLICATION SIGN}", "x")
    return " ".join(plain.split())


class MethodologyTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.example = WorkedExample()
        cls.document = (ROOT / "docs" / "methodology.md").read_text(encoding="utf-8")

    def test_every_table_holds_the_figures_of_the_model(self) -> None:
        published: dict[str, list[list[str]]] = {}
        for table in re.findall(r"(?:^\|.*\n)+", self.document, re.MULTILINE):
            header, _, *rows = table.splitlines()
            if FIGURE.search(table):
                published[header] = [
                    [cell.strip() for cell in row.strip("|").split("|")] for row in rows
                ]
        expected = self.example.tables()
        self.assertEqual(list(published), list(expected))
        for header, rows in expected.items():
            with self.subTest(header=header):
                self.assertEqual(published[header], rows)

    def test_every_figure_of_the_text_is_the_one_of_the_model(self) -> None:
        text = normalized(re.sub(r"^\|.*\n", "", self.document, flags=re.MULTILINE))
        for statement in self.example.statements():
            with self.subTest(statement=statement):
                self.assertIn(normalized(statement), text)
            text = text.replace(normalized(statement), " [checked] ")
        unchecked = [text[max(0, m.start() - 60) : m.end() + 20] for m in FIGURE.finditer(text)]
        self.assertEqual(unchecked, [])


if __name__ == "__main__":
    unittest.main()
