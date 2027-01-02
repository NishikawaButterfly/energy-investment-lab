"""Debt schedule, equity cash flows, and DSCR for a single annuity loan."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import expm1, isfinite, log1p

from investlab.engine import ProjectResult, evaluate_project, internal_rate_of_return
from investlab.models import Asset
from investlab.rates import present_value

_MAX_LOAN_RATE_FRACTION = 1.0
_MAX_COST_OF_EQUITY_FRACTION = 1.0
_MAX_TENOR_YEARS = 50


@dataclass(frozen=True, slots=True)
class Loan:
    """A single loan drawn in full at year 0 and repaid as an annuity.

    The rate is a plain fraction, so 0.06 is six percent. A zero rate
    repays the principal in equal parts.

    ``cost_of_equity_fraction`` is the yearly return equity requires with
    this loan in place, after corporate tax. It travels with the loan
    because the loan is what makes equity riskier than the project, so a
    different loan calls for a different value. It has no default on
    purpose: the asset's discount rate does not price that risk, and
    nothing falls back to it.
    """

    principal_eur: float
    rate_fraction: float
    tenor_years: int
    cost_of_equity_fraction: float

    def __post_init__(self) -> None:
        if not isfinite(self.principal_eur):
            raise ValueError("principal_eur must be finite")
        if self.principal_eur <= 0:
            raise ValueError("principal_eur must be greater than zero")
        if not isfinite(self.rate_fraction):
            raise ValueError("rate_fraction must be finite")
        if not 0 <= self.rate_fraction <= _MAX_LOAN_RATE_FRACTION:
            raise ValueError(
                f"rate_fraction must be a fraction between zero and {_MAX_LOAN_RATE_FRACTION:g}"
            )
        if isinstance(self.tenor_years, bool) or not isinstance(self.tenor_years, int):
            raise ValueError("tenor_years must be an integer number of years")
        if not 1 <= self.tenor_years <= _MAX_TENOR_YEARS:
            raise ValueError(f"tenor_years must be between 1 and {_MAX_TENOR_YEARS}")
        if not isfinite(self.cost_of_equity_fraction):
            raise ValueError("cost_of_equity_fraction must be finite")
        if not 0 <= self.cost_of_equity_fraction <= _MAX_COST_OF_EQUITY_FRACTION:
            raise ValueError(
                "cost_of_equity_fraction must be a fraction between zero and "
                f"{_MAX_COST_OF_EQUITY_FRACTION:g}"
            )

    @property
    def annuity_payment_eur(self) -> float:
        """The constant annual debt service that repays the loan over the tenor."""

        if self.rate_fraction == 0:
            return self.principal_eur / self.tenor_years
        # 1 - (1 + rate) ** -years, without the subtraction that loses the
        # digits of a rate close to zero.
        denominator = -expm1(-self.tenor_years * log1p(self.rate_fraction))
        factor = self.rate_fraction / denominator
        return self.principal_eur * factor


@dataclass(frozen=True, slots=True)
class AmortizationRow:
    """One year of the amortization table."""

    year: int
    opening_balance_eur: float
    interest_eur: float
    principal_eur: float
    payment_eur: float
    closing_balance_eur: float


@dataclass(frozen=True, slots=True)
class DscrRow:
    """Debt service cover for one year while the loan is outstanding.

    CFADS is the project cash flow of the year before any debt service:
    revenue minus opex, and minus the tax of the year in the rows of an
    after-tax evaluation.
    """

    year: int
    cfads_eur: float
    debt_service_eur: float
    dscr: float


@dataclass(frozen=True, slots=True)
class FinancedResult:
    """The levered view of a project: debt schedule, equity flows, and DSCR.

    Everything here is before tax, the DSCR included.
    ``equity_discount_rate_fraction`` is the rate behind the equity NPV,
    here and in the after-tax layer: the loan's cost of equity. Without a
    loan it is the asset's discount rate, the equity numbers equal the
    project numbers exactly, and the debt tables are empty.
    """

    project: ProjectResult
    loan: Loan | None
    amortization: tuple[AmortizationRow, ...]
    dscr_rows: tuple[DscrRow, ...]
    minimum_dscr_row: DscrRow | None
    equity_cash_flows_eur: tuple[float, ...]
    equity_discount_rate_fraction: float
    equity_npv_eur: float
    equity_irr_fraction: float | None


def build_amortization(loan: Loan) -> tuple[AmortizationRow, ...]:
    """Build the year-by-year amortization table for the loan.

    Every year pays the annuity, split into interest on the opening
    balance and principal. The final payment retires the remaining
    balance exactly, absorbing sub-cent floating-point residue, so the
    closing balance ends at exactly zero.
    """

    payment = loan.annuity_payment_eur
    balance = loan.principal_eur
    rows: list[AmortizationRow] = []
    for year in range(1, loan.tenor_years + 1):
        interest = balance * loan.rate_fraction
        if year == loan.tenor_years:
            principal = balance
        else:
            principal = payment - interest
        closing = balance - principal
        rows.append(
            AmortizationRow(
                year=year,
                opening_balance_eur=balance,
                interest_eur=interest,
                principal_eur=principal,
                payment_eur=interest + principal,
                closing_balance_eur=closing,
            )
        )
        balance = closing
    return tuple(rows)


def build_dscr_rows(
    amortization: Sequence[AmortizationRow], cash_flows_eur: Sequence[float]
) -> tuple[DscrRow, ...]:
    """Divide the cash flow of each year with debt service by that service.

    ``cash_flows_eur`` holds the project cash flows from year 0 on, before
    debt service. The tax basis of the cover is the basis of those flows.
    """

    return tuple(
        DscrRow(
            year=row.year,
            cfads_eur=cash_flows_eur[row.year],
            debt_service_eur=row.payment_eur,
            dscr=cash_flows_eur[row.year] / row.payment_eur,
        )
        for row in amortization
    )


def evaluate_financed_project(asset: Asset, loan: Loan | None = None) -> FinancedResult:
    """Evaluate the project with an optional loan drawn in full at year 0.

    Equity receives the loan principal at year 0 and pays the debt
    service out of each operating year's cash flow. What is left is
    discounted at the loan's cost of equity, while the project view keeps
    the asset's discount rate. With ``loan`` set to ``None`` the result
    reproduces the unlevered project exactly.
    """

    project = evaluate_project(asset)
    if loan is None:
        return FinancedResult(
            project=project,
            loan=None,
            amortization=(),
            dscr_rows=(),
            minimum_dscr_row=None,
            equity_cash_flows_eur=project.cash_flows_eur,
            equity_discount_rate_fraction=asset.discount_rate_fraction,
            equity_npv_eur=project.npv_eur,
            equity_irr_fraction=project.irr_fraction,
        )

    if loan.principal_eur > asset.capex_eur:
        raise ValueError("loan principal_eur must not exceed the asset capex_eur")
    if loan.tenor_years > asset.project_life_years:
        raise ValueError("loan tenor_years must not exceed the asset project_life_years")

    amortization = build_amortization(loan)
    service_by_year = {row.year: row.payment_eur for row in amortization}
    equity_cash_flows = [project.rows[0].net_cash_flow_eur + loan.principal_eur]
    for row in project.rows[1:]:
        equity_cash_flows.append(row.net_cash_flow_eur - service_by_year.get(row.year, 0.0))
    dscr_rows = build_dscr_rows(amortization, project.cash_flows_eur)
    return FinancedResult(
        project=project,
        loan=loan,
        amortization=amortization,
        dscr_rows=dscr_rows,
        minimum_dscr_row=min(dscr_rows, key=lambda row: row.dscr),
        equity_cash_flows_eur=tuple(equity_cash_flows),
        equity_discount_rate_fraction=loan.cost_of_equity_fraction,
        equity_npv_eur=present_value(loan.cost_of_equity_fraction, equity_cash_flows),
        equity_irr_fraction=internal_rate_of_return(equity_cash_flows),
    )
