"""Frozen input models that describe an energy asset's investment case."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

_MAX_PROJECT_LIFE_YEARS = 50
_MAX_MONETARY_INPUT_EUR = 1_000_000_000_000_000.0
_MAX_ESCALATION_FRACTION = 1.0
_MAX_DISCOUNT_RATE_FRACTION = 1.0


def _require_finite(name: str, value: float) -> None:
    if not isfinite(value):
        raise ValueError(f"{name} must be finite")


def _require_positive_money(name: str, value: float) -> None:
    _require_finite(name, value)
    if value <= 0:
        raise ValueError(f"{name} must be greater than zero")
    if value > _MAX_MONETARY_INPUT_EUR:
        raise ValueError(f"{name} must not exceed {_MAX_MONETARY_INPUT_EUR:g}")


def _require_nonnegative_money(name: str, value: float) -> None:
    _require_finite(name, value)
    if value < 0:
        raise ValueError(f"{name} must be greater than or equal to zero")
    if value > _MAX_MONETARY_INPUT_EUR:
        raise ValueError(f"{name} must not exceed {_MAX_MONETARY_INPUT_EUR:g}")


def _require_escalation(name: str, value: float) -> None:
    _require_finite(name, value)
    if not -_MAX_ESCALATION_FRACTION < value <= _MAX_ESCALATION_FRACTION:
        raise ValueError(
            f"{name} must be a fraction greater than -1 and at most {_MAX_ESCALATION_FRACTION:g}"
        )


@dataclass(frozen=True, slots=True)
class RevenueStream:
    """One revenue line: a year-1 amount that escalates every following year.

    It is earned from ``first_year`` to ``last_year``, both included and counted
    as operating years. Without them it is earned from year 1 to the end of the
    project. The amount is the one of year 1 also for a line that starts later.
    """

    name: str
    year_one_amount_eur: float
    escalation_fraction_per_year: float = 0.0
    first_year: int | None = None
    last_year: int | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("revenue stream name must not be blank")
        _require_positive_money("year_one_amount_eur", self.year_one_amount_eur)
        _require_escalation("escalation_fraction_per_year", self.escalation_fraction_per_year)
        for name, year in self.stated_years():
            if isinstance(year, bool) or not isinstance(year, int) or year < 1:
                raise ValueError(f"{name} must be a whole number of 1 or more")
        if self.first_year and self.last_year and self.last_year < self.first_year:
            raise ValueError("last_year must not be before first_year")

    def stated_years(self) -> list[tuple[str, int]]:
        """The names and values of the years that the line states."""

        years = (("first_year", self.first_year), ("last_year", self.last_year))
        return [(name, year) for name, year in years if year is not None]

    def amount_in_year(self, year: int) -> float:
        """Escalated amount for operating ``year``, or zero if the line earns nothing then."""

        if year < 1:
            raise ValueError("year must be one or greater")
        if year < (self.first_year or 1) or year > (self.last_year or year):
            return 0.0
        return self.year_one_amount_eur * (1 + self.escalation_fraction_per_year) ** (year - 1)


@dataclass(frozen=True, slots=True)
class Asset:
    """An energy asset described by its capex, revenues, opex, and discount rate.

    Capex is spent at year 0. Every operating year from 1 to
    ``project_life_years`` earns the escalated revenues and pays the
    escalated fixed opex. All rates are plain fractions, so 0.08 is
    eight percent.
    """

    name: str
    project_life_years: int
    capex_eur: float
    revenues: tuple[RevenueStream, ...]
    fixed_opex_eur: float
    opex_escalation_fraction_per_year: float = 0.0
    discount_rate_fraction: float = 0.0

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("asset name must not be blank")
        if isinstance(self.project_life_years, bool) or not isinstance(
            self.project_life_years, int
        ):
            raise ValueError("project_life_years must be an integer number of years")
        if not 1 <= self.project_life_years <= _MAX_PROJECT_LIFE_YEARS:
            raise ValueError(f"project_life_years must be between 1 and {_MAX_PROJECT_LIFE_YEARS}")
        _require_positive_money("capex_eur", self.capex_eur)
        if not self.revenues:
            raise ValueError("at least one revenue stream is required")
        names = [stream.name for stream in self.revenues]
        if len(set(names)) != len(names):
            raise ValueError("revenue stream names must be unique")
        for stream in self.revenues:
            for name, year in stream.stated_years():
                if year > self.project_life_years:
                    raise ValueError(
                        f"{name} of revenue stream {stream.name!r} is {year}, "
                        f"but the last year of the project is {self.project_life_years}"
                    )
        _require_nonnegative_money("fixed_opex_eur", self.fixed_opex_eur)
        _require_escalation(
            "opex_escalation_fraction_per_year", self.opex_escalation_fraction_per_year
        )
        _require_finite("discount_rate_fraction", self.discount_rate_fraction)
        if not 0 <= self.discount_rate_fraction <= _MAX_DISCOUNT_RATE_FRACTION:
            raise ValueError(
                "discount_rate_fraction must be a fraction between zero and "
                f"{_MAX_DISCOUNT_RATE_FRACTION:g}"
            )

    def revenue_in_year(self, year: int) -> float:
        """Total escalated revenue across every stream for operating ``year``."""

        return sum(stream.amount_in_year(year) for stream in self.revenues)

    def opex_in_year(self, year: int) -> float:
        """Escalated fixed opex for operating ``year``; year 1 is the base amount."""

        if year < 1:
            raise ValueError("year must be one or greater")
        return self.fixed_opex_eur * (1 + self.opex_escalation_fraction_per_year) ** (year - 1)
