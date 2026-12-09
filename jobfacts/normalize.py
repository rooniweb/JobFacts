"""Deterministic normalisation: annual pay in USD and eligibility resolution.

Nothing here is learned. The model copies facts as written; this module turns them into
comparable numbers and a verdict a candidate can act on.
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources

from jobfacts.geo import expand_region
from jobfacts.schema import AnnualPayUSD, JobFacts, RawFacts

PERIOD_FACTOR = {"hour": 2080, "day": 260, "week": 52, "month": 12, "year": 1}

VERDICTS = ("eligible", "preferred", "not_eligible", "unknown")


@lru_cache(maxsize=1)
def fx_table() -> dict:
    text = resources.files("jobfacts.data").joinpath("fx_rates.json").read_text(encoding="utf-8")
    return json.loads(text)


def to_annual_usd(amount: float | None, currency: str | None, period: str | None) -> float | None:
    if amount is None or currency is None or period is None:
        return None
    rate = fx_table()["to_usd"].get(currency)
    if rate is None:
        return None
    return round(amount * PERIOD_FACTOR[period] * rate, 2)


def annual_pay(raw: RawFacts) -> AnnualPayUSD | None:
    p = raw.pay
    if p is None:
        return None
    lo = to_annual_usd(p.min, p.currency, p.period)
    hi = to_annual_usd(p.max, p.currency, p.period)
    if lo is None and hi is None:
        return None
    return AnnualPayUSD(min=lo, max=hi)


def eligible_set(raw: RawFacts) -> tuple[str, set[str] | None]:
    """Return (scope, countries). scope is worldwide, restricted or unknown."""
    e = raw.eligibility
    if "WORLDWIDE" in e.regions:
        return "worldwide", None
    if not e.regions and not e.countries:
        # Only preferences or exclusions stated: the base set is unknown.
        return "unknown", None
    out: set[str] = set(e.countries)
    for r in e.regions:
        members = expand_region(r)
        if members:
            out |= members
    out -= set(e.excluded_countries)
    return "restricted", out


def verdict(raw: RawFacts, country: str) -> str:
    """Can someone based in ``country`` apply? See TRD §3 for the rules."""
    c = country.strip().upper()
    e = raw.eligibility
    if c in e.excluded_countries:
        return "not_eligible"
    if c in e.preferred_countries:
        return "preferred"
    scope, countries = eligible_set(raw)
    if scope == "worldwide":
        return "eligible"
    if scope == "unknown":
        return "unknown"
    return "eligible" if c in (countries or set()) else "not_eligible"


def normalise(raw: RawFacts) -> JobFacts:
    scope, countries = eligible_set(raw)
    return JobFacts(
        **raw.model_dump(),
        pay_annual_usd=annual_pay(raw),
        eligible_countries=sorted(countries) if countries is not None else None,
        eligibility_scope=scope,
    )
