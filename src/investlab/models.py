"""Frozen input models that describe an energy asset's investment case."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import isfinite

_MAX_PROJECT_LIFE_YEARS = 50
_MAX_ENERGY_INPUT_MWH = 1_000_000_000_000.0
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
class EnergyProfile:
    """Annual energy in MWh: a year-1 amount that degrades every following year.

    For a generator this is the energy produced; for a storage asset it
    is the energy discharged. Degradation is a plain fraction, so 0.005
    is half a percent per year.
    """

    year_one_energy_mwh: float
    degradation_fraction_per_year: float = 0.0

    def __post_init__(self) -> None:
        if not isfinite(self.year_one_energy_mwh):
            raise ValueError("year_one_energy_mwh must be finite")
        if self.year_one_energy_mwh <= 0:
            raise ValueError("year_one_energy_mwh must be greater than zero")
        if self.year_one_energy_mwh > _MAX_ENERGY_INPUT_MWH:
            raise ValueError(f"year_one_energy_mwh must not exceed {_MAX_ENERGY_INPUT_MWH:g}")
        if not isfinite(self.degradation_fraction_per_year):
            raise ValueError("degradation_fraction_per_year must be finite")
        if not 0 <= self.degradation_fraction_per_year < 1:
            raise ValueError(
                "degradation_fraction_per_year must be a fraction of at least zero and below one"
            )

    def energy_in_year(self, year: int) -> float:
        """Degraded energy for operating ``year``; year 1 is the base amount."""

        if year < 1:
            raise ValueError("year must be one or greater")
        return self.year_one_energy_mwh * (1 - self.degradation_fraction_per_year) ** (year - 1)


class _RevenueLine:
    """What both kinds of revenue have: a name, an escalation, and the years they earn in."""

    __slots__ = ()

    name: str
    escalation_fraction_per_year: float
    first_year: int | None
    last_year: int | None

    def _check(self) -> None:
        if not self.name.strip():
            raise ValueError("revenue stream name must not be blank")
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

    def _growth_to(self, year: int) -> float:
        """What a value of year 1 is multiplied by, which is zero if nothing is earned then."""

        if year < 1:
            raise ValueError("year must be one or greater")
        if year < (self.first_year or 1) or year > (self.last_year or year):
            return 0.0
        return (1 + self.escalation_fraction_per_year) ** (year - 1)


@dataclass(frozen=True, slots=True)
class RevenueStream(_RevenueLine):
    """One revenue line in euros: a year-1 amount that escalates every following year.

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
        self._check()
        _require_positive_money("year_one_amount_eur", self.year_one_amount_eur)

    def amount_in_year(self, year: int, energy: EnergyProfile | None = None) -> float:
        """Escalated amount for operating ``year``, whatever the energy of the asset is."""

        return self.year_one_amount_eur * self._growth_to(year)

    @property
    def base(self) -> float:
        """The value of year 1 from which the line escalates."""

        return self.year_one_amount_eur

    def with_base(self, value: float) -> RevenueStream:
        """The same line with another amount in year 1."""

        return replace(self, year_one_amount_eur=value)


@dataclass(frozen=True, slots=True)
class PricedRevenue(_RevenueLine):
    """One revenue line sold by the MWh: a year-1 price that escalates every following year.

    It earns the price of each year times the energy of the asset in that year, so
    it follows the yield and its degradation. The years are as in ``RevenueStream``.
    """

    name: str
    year_one_price_eur_per_mwh: float
    escalation_fraction_per_year: float = 0.0
    first_year: int | None = None
    last_year: int | None = None

    def __post_init__(self) -> None:
        self._check()
        _require_positive_money("year_one_price_eur_per_mwh", self.year_one_price_eur_per_mwh)

    def price_in_year(self, year: int) -> float:
        """Escalated price for operating ``year``, or zero if nothing is sold then."""

        return self.year_one_price_eur_per_mwh * self._growth_to(year)

    def amount_in_year(self, year: int, energy: EnergyProfile | None) -> float:
        """The price of operating ``year`` times the energy of the asset in it."""

        if energy is None:
            raise ValueError(
                f"revenue stream {self.name!r} has a price per MWh, "
                "which needs the energy of the asset"
            )
        return self.price_in_year(year) * energy.energy_in_year(year)

    @property
    def base(self) -> float:
        """The value of year 1 from which the line escalates."""

        return self.year_one_price_eur_per_mwh

    def with_base(self, value: float) -> PricedRevenue:
        """The same line with another price in year 1."""

        return replace(self, year_one_price_eur_per_mwh=value)


@dataclass(frozen=True, slots=True)
class Asset:
    """An energy asset described by its capex, revenues, opex, and discount rate.

    Capex is spent at year 0. Every operating year from 1 to
    ``project_life_years`` earns the escalated revenues and pays the
    escalated fixed opex. A revenue with a price per MWh takes its volume
    from ``energy``. All rates are plain fractions, so 0.08 is eight percent.
    """

    name: str
    project_life_years: int
    capex_eur: float
    revenues: tuple[RevenueStream | PricedRevenue, ...]
    fixed_opex_eur: float
    opex_escalation_fraction_per_year: float = 0.0
    discount_rate_fraction: float = 0.0
    energy: EnergyProfile | None = None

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
            stream.amount_in_year(1, self.energy)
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

    @property
    def revenues_that_follow_the_energy(self) -> tuple[str, ...]:
        """The names of the revenues that have a price per MWh."""

        return tuple(line.name for line in self.revenues if isinstance(line, PricedRevenue))

    def revenue_in_year(self, year: int) -> float:
        """Total escalated revenue across every stream for operating ``year``."""

        return sum(stream.amount_in_year(year, self.energy) for stream in self.revenues)

    def opex_in_year(self, year: int) -> float:
        """Escalated fixed opex for operating ``year``; year 1 is the base amount."""

        if year < 1:
            raise ValueError("year must be one or greater")
        return self.fixed_opex_eur * (1 + self.opex_escalation_fraction_per_year) ** (year - 1)
