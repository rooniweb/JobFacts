"""Extraction schema.

``RawFacts`` is what an engine returns: facts copied as written in the listing, every field
nullable (``None`` means *not stated*). ``JobFacts`` adds the deterministic normalisation
computed by :mod:`jobfacts.normalize`.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = "1"


class Period(StrEnum):
    hour = "hour"
    day = "day"
    week = "week"
    month = "month"
    year = "year"


class EmploymentType(StrEnum):
    full_time = "full_time"
    part_time = "part_time"
    contract = "contract"
    freelance = "freelance"
    internship = "internship"


class Remote(StrEnum):
    fully_remote = "fully_remote"
    hybrid = "hybrid"
    onsite = "onsite"


class Seniority(StrEnum):
    intern = "intern"
    junior = "junior"
    mid = "mid"
    senior = "senior"
    lead = "lead"


class Region(StrEnum):
    WORLDWIDE = "WORLDWIDE"
    EUROPE = "EUROPE"
    EU = "EU"
    EMEA = "EMEA"
    AFRICA = "AFRICA"
    NORTH_AMERICA = "NORTH_AMERICA"
    LATAM = "LATAM"
    AMERICAS = "AMERICAS"
    APAC = "APAC"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)


def _as_list(values: Any) -> list:
    """Empty or null means *not stated*; anything else must be a list.

    A scalar or an object (``1``, ``true``, ``"EU"``, ``{"SN": true}``) would otherwise raise a
    ``TypeError`` or be iterated character by character or key by key; a ``ValueError`` makes
    Pydantic report a regular schema violation.
    """
    if not values:
        return []
    if not isinstance(values, list | tuple | set):
        raise ValueError(f"expected a list, got {type(values).__name__}")
    return list(values)


def _upper_codes(values: Any, length: int) -> list[str]:
    out: list[str] = []
    for v in _as_list(values):
        code = str(v).strip().upper()
        if len(code) != length or not code.isalpha():
            raise ValueError(f"invalid code {v!r}")
        if code not in out:
            out.append(code)
    return sorted(out)


class Pay(_Strict):
    min: float | None = Field(default=None, ge=0)
    max: float | None = Field(default=None, ge=0)
    currency: str | None = None
    period: Period | None = None

    @field_validator("currency")
    @classmethod
    def _currency(cls, v: str | None) -> str | None:
        if v is None:
            return None
        code = v.strip().upper()
        if len(code) != 3 or not code.isalpha():
            raise ValueError("currency must be an ISO 4217 code")
        return code

    @model_validator(mode="after")
    def _order(self) -> Pay:
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("pay.min greater than pay.max")
        return self

    def is_empty(self) -> bool:
        return self.min is None and self.max is None


class Eligibility(_Strict):
    regions: list[Region] = Field(default_factory=list)
    countries: list[str] = Field(default_factory=list)
    excluded_countries: list[str] = Field(default_factory=list)
    preferred_countries: list[str] = Field(default_factory=list)

    @field_validator("regions", mode="before")
    @classmethod
    def _regions(cls, v: Any) -> list[str]:
        seen: list[str] = []
        for r in _as_list(v):
            r = str(r).strip().upper()
            if r not in seen:
                seen.append(r)
        return sorted(seen)

    @field_validator("countries", "excluded_countries", "preferred_countries", mode="before")
    @classmethod
    def _countries(cls, v: Any) -> list[str]:
        return _upper_codes(v, 2)

    def is_empty(self) -> bool:
        return not (self.regions or self.countries or self.excluded_countries or self.preferred_countries)


class Timezone(_Strict):
    utc_min: float = Field(ge=-12, le=14)
    utc_max: float = Field(ge=-12, le=14)

    @model_validator(mode="after")
    def _order(self) -> Timezone:
        if self.utc_min > self.utc_max:
            raise ValueError("timezone.utc_min greater than utc_max")
        return self


class RawFacts(_Strict):
    """Facts as written in the listing. This is the model's output contract."""

    pay: Pay | None = None
    employment_type: EmploymentType | None = None
    remote: Remote | None = None
    eligibility: Eligibility = Field(default_factory=Eligibility)
    timezone: Timezone | None = None
    seniority: Seniority | None = None
    languages: list[str] = Field(default_factory=list)
    visa_sponsorship: bool | None = None

    @field_validator("languages", mode="before")
    @classmethod
    def _languages(cls, v: Any) -> list[str]:
        return [c.lower() for c in _upper_codes(v, 2)]

    @field_validator("pay", mode="after")
    @classmethod
    def _empty_pay(cls, v: Pay | None) -> Pay | None:
        return None if v is not None and v.is_empty() else v

    @field_validator("eligibility", mode="before")
    @classmethod
    def _null_eligibility(cls, v: Any) -> Any:
        return {} if v is None else v

    def canonical(self) -> dict[str, Any]:
        """Stable dict used for training targets and comparisons."""
        return self.model_dump(mode="json")


class AnnualPayUSD(_Strict):
    min: float | None = None
    max: float | None = None


class JobFacts(RawFacts):
    """RawFacts plus deterministic normalisation."""

    pay_annual_usd: AnnualPayUSD | None = None
    eligible_countries: list[str] | None = None  # None = worldwide or unknown, see eligibility_scope
    eligibility_scope: str = "unknown"  # worldwide | restricted | unknown


FIELDS = [
    "pay",
    "employment_type",
    "remote",
    "eligibility",
    "timezone",
    "seniority",
    "languages",
    "visa_sponsorship",
]


def raw_json_schema() -> dict[str, Any]:
    """JSON schema of RawFacts, used for structured output with API engines."""
    return RawFacts.model_json_schema()
