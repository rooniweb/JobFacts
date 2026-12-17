import pytest
from pydantic import ValidationError

from jobfacts.geo import REGIONS
from jobfacts.normalize import annual_pay, normalise, to_annual_usd, verdict
from jobfacts.pii import redact
from jobfacts.schema import RawFacts, raw_json_schema


def facts(**kw) -> RawFacts:
    return RawFacts.model_validate(kw)


# ---------------------------------------------------------------- schema

def test_empty_facts_are_valid_and_canonical():
    f = RawFacts()
    assert f.pay is None and f.eligibility.regions == [] and f.languages == []
    assert set(f.canonical()) == {"pay", "employment_type", "remote", "eligibility", "timezone", "seniority",
                                  "languages", "visa_sponsorship"}


def test_codes_are_normalised_and_deduplicated():
    f = facts(eligibility={"regions": ["emea", "EMEA"], "countries": ["fr", "SN", "fr"]}, languages=["EN", "fr"])
    assert f.eligibility.regions == ["EMEA"]
    assert f.eligibility.countries == ["FR", "SN"]
    assert f.languages == ["en", "fr"]


@pytest.mark.parametrize("bad", [
    {"pay": {"min": 10, "max": 5, "currency": "USD", "period": "year"}},
    {"pay": {"min": 10, "currency": "DOLLARS", "period": "year"}},
    {"pay": {"min": 10, "currency": "USD", "period": "fortnight"}},
    {"timezone": {"utc_min": 3, "utc_max": -3}},
    {"eligibility": {"countries": ["France"]}},
    {"remote": "sometimes"},
    {"unexpected_field": 1},
    # a scalar or an object where a list is expected is a schema violation, not a TypeError
    {"languages": 1},
    {"languages": "en"},
    {"eligibility": {"regions": True}},
    {"eligibility": {"regions": "WORLDWIDE"}},
    {"eligibility": {"countries": 5}},
    {"eligibility": {"excluded_countries": {"RU": True}}},
])
def test_invalid_outputs_are_rejected(bad):
    with pytest.raises(ValidationError):
        RawFacts.model_validate(bad)


@pytest.mark.parametrize("empty", [None, [], ""])
def test_null_or_empty_lists_mean_not_stated(empty):
    f = facts(eligibility={"regions": empty, "countries": empty}, languages=empty)
    assert f.eligibility.regions == [] and f.eligibility.countries == [] and f.languages == []


def test_empty_pay_object_becomes_null():
    assert facts(pay={"min": None, "max": None, "currency": "USD", "period": "year"}).pay is None


def test_json_schema_exposes_all_fields():
    props = raw_json_schema()["properties"]
    assert {"pay", "eligibility", "timezone", "visa_sponsorship"} <= set(props)


# ---------------------------------------------------------------- normalisation

@pytest.mark.parametrize("amount,cur,period,expected", [
    (6000, "USD", "month", 72000), (50, "USD", "hour", 104000), (500, "USD", "day", 130000),
    (100000, "USD", "year", 100000), (None, "USD", "year", None), (100, "ZZZ", "year", None),
])
def test_to_annual_usd(amount, cur, period, expected):
    assert to_annual_usd(amount, cur, period) == expected


def test_annual_pay_converts_currency():
    a = annual_pay(facts(pay={"min": 1000, "max": 2000, "currency": "EUR", "period": "month"}))
    assert a.min == pytest.approx(12000 * 1.08) and a.max == pytest.approx(24000 * 1.08)


def test_verdict_worldwide_with_exclusion_and_preference():
    f = facts(eligibility={"regions": ["WORLDWIDE"], "excluded_countries": ["RU"], "preferred_countries": ["US"]})
    assert verdict(f, "SN") == "eligible"
    assert verdict(f, "RU") == "not_eligible"
    assert verdict(f, "us") == "preferred"


def test_verdict_regions_and_countries():
    f = facts(eligibility={"regions": ["AFRICA"], "countries": ["FR"]})
    assert verdict(f, "SN") == "eligible"
    assert verdict(f, "FR") == "eligible"
    assert verdict(f, "DE") == "not_eligible"


def test_verdict_unknown_when_nothing_stated():
    assert verdict(RawFacts(), "SN") == "unknown"
    assert verdict(facts(eligibility={"preferred_countries": ["GB"]}), "SN") == "unknown"


def test_normalise_scope():
    assert normalise(facts(eligibility={"regions": ["WORLDWIDE"]})).eligibility_scope == "worldwide"
    n = normalise(facts(eligibility={"regions": ["EU"], "excluded_countries": ["FR"]}))
    assert n.eligibility_scope == "restricted" and "FR" not in n.eligible_countries and "DE" in n.eligible_countries


def test_region_tables_are_consistent():
    assert REGIONS["EU"] <= REGIONS["EUROPE"] <= REGIONS["EMEA"]
    assert REGIONS["NORTH_AMERICA"] <= REGIONS["AMERICAS"]
    assert "SN" in REGIONS["AFRICA"] and "SN" in REGIONS["EMEA"]


# ---------------------------------------------------------------- PII

def test_redaction_of_contacts():
    r = redact("Write to jane.doe@example.com, call +1 555 0123 4567 or https://www.linkedin.com/in/jane-doe")
    assert "example.com" not in r.text and "555" not in r.text and "linkedin" not in r.text
    assert r.counts == {"email": 1, "phone": 1, "personal_url": 1}


@pytest.mark.parametrize("text", [
    "Salary: 120 000 - 150 000 € par an", "Founded 2015-2024", "Salaire : 1 500 000 FCFA par mois",
    "Pay band: $97,000-$165,000", "Apply on https://careers.example.org/jobs/42",
])
def test_redaction_keeps_amounts_and_company_links(text):
    assert redact(text).text == text
