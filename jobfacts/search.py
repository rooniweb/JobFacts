"""Deterministic search filter over extracted fact sheets.

First increment of the search roadmap item: keep the listings that match a candidate's minimum
annual pay, country and UTC offset. Nothing is learned; every decision reuses the normalisation
in :mod:`jobfacts.normalize`, so the same fact sheet always gives the same answer.

Each criterion has three outcomes. ``match`` and ``no_match`` are decided by what the listing
states; ``unknown`` means the listing does not state that fact (no pay, no eligibility, no
timezone, or an open-ended pay range whose stated bound is below the minimum). Unknown listings
are dropped unless the filter sets ``include_unknown``: *not stated* is never read as a yes.
"""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict, Field, field_validator

from jobfacts.normalize import verdict
from jobfacts.schema import JobFacts

MATCH, NO_MATCH, UNKNOWN = "match", "no_match", "unknown"


class SearchFilter(BaseModel):
    """A candidate's criteria. A criterion left to ``None`` is not applied."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    min_annual_usd: float | None = Field(default=None, ge=0)
    country: str | None = None
    utc_offset: float | None = Field(default=None, ge=-12, le=14)
    tz_tolerance_h: float = Field(default=0, ge=0, le=12)
    include_unknown: bool = False

    @field_validator("country")
    @classmethod
    def _country(cls, v: str | None) -> str | None:
        if v is None:
            return None
        code = v.strip().upper()
        if len(code) != 2 or not code.isalpha():
            raise ValueError("country must be an ISO 3166-1 alpha-2 code")
        return code


def _pay(facts: JobFacts, minimum: float) -> str:
    pay = facts.pay_annual_usd
    if pay is None or (pay.min is None and pay.max is None):
        return UNKNOWN  # not stated, or a currency missing from the FX table
    if pay.max is not None:
        return MATCH if pay.max >= minimum else NO_MATCH
    # Only a lower bound ("from $100k"): open-ended, so a bound below the minimum proves nothing.
    return MATCH if pay.min >= minimum else UNKNOWN


def _country(facts: JobFacts, country: str) -> str:
    v = verdict(facts, country)
    if v in ("eligible", "preferred"):
        return MATCH
    return NO_MATCH if v == "not_eligible" else UNKNOWN


def _timezone(facts: JobFacts, offset: float, tolerance: float) -> str:
    tz = facts.timezone
    if tz is None:
        return UNKNOWN
    distance = max(0.0, tz.utc_min - offset, offset - tz.utc_max)
    return MATCH if distance <= tolerance else NO_MATCH


def check(facts: JobFacts, f: SearchFilter) -> dict[str, str]:
    """Outcome per criterion set in ``f``: ``{"pay" | "country" | "timezone": match | no_match | unknown}``."""
    out: dict[str, str] = {}
    if f.min_annual_usd is not None:
        out["pay"] = _pay(facts, f.min_annual_usd)
    if f.country is not None:
        out["country"] = _country(facts, f.country)
    if f.utc_offset is not None:
        out["timezone"] = _timezone(facts, f.utc_offset, f.tz_tolerance_h)
    return out


def matches(facts: JobFacts, f: SearchFilter) -> bool:
    outcomes = check(facts, f).values()
    if NO_MATCH in outcomes:
        return False
    return f.include_unknown or UNKNOWN not in outcomes


def search(sheets: Iterable[JobFacts], f: SearchFilter) -> list[JobFacts]:
    """Fact sheets that match ``f``, in input order."""
    return [s for s in sheets if matches(s, f)]
