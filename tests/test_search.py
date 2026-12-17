import pytest
from pydantic import ValidationError

from jobfacts import synth
from jobfacts.normalize import normalise, verdict
from jobfacts.schema import JobFacts, RawFacts
from jobfacts.search import MATCH, NO_MATCH, UNKNOWN, SearchFilter, check, matches, search


def sheet(**kw) -> JobFacts:
    return normalise(RawFacts.model_validate(kw))


USD_YEAR = {"currency": "USD", "period": "year"}


# ---------------------------------------------------------------- pay

@pytest.mark.parametrize("pay, outcome", [
    ({"min": 90_000, "max": 130_000, **USD_YEAR}, MATCH),       # top of the range reaches the minimum
    ({"min": 60_000, "max": 90_000, **USD_YEAR}, NO_MATCH),
    ({"max": 120_000, **USD_YEAR}, MATCH),                      # "up to $120k"
    ({"max": 80_000, **USD_YEAR}, NO_MATCH),                    # "up to $80k"
    ({"min": 110_000, **USD_YEAR}, MATCH),                      # "from $110k"
    ({"min": 70_000, **USD_YEAR}, UNKNOWN),                     # "from $70k": open-ended, proves nothing
    ({"min": 9_000, "max": 9_000, "currency": "USD", "period": "month"}, MATCH),  # 108k a year
    ({"min": 100_000, "max": 120_000, "currency": "ZZZ", "period": "year"}, UNKNOWN),  # no FX rate
    (None, UNKNOWN),
])
def test_pay_criterion_uses_annual_usd(pay, outcome):
    assert check(sheet(pay=pay), SearchFilter(min_annual_usd=100_000)) == {"pay": outcome}


# ---------------------------------------------------------------- country

@pytest.mark.parametrize("eligibility, outcome", [
    ({"regions": ["WORLDWIDE"]}, MATCH),
    ({"regions": ["AFRICA"]}, MATCH),
    ({"countries": ["US", "CA"]}, NO_MATCH),
    ({"regions": ["WORLDWIDE"], "excluded_countries": ["SN"]}, NO_MATCH),
    ({"regions": ["EU"], "preferred_countries": ["SN"]}, MATCH),
    ({}, UNKNOWN),
])
def test_country_criterion_follows_the_verdict(eligibility, outcome):
    assert check(sheet(eligibility=eligibility), SearchFilter(country="sn")) == {"country": outcome}


# ---------------------------------------------------------------- timezone

@pytest.mark.parametrize("tz, tolerance, outcome", [
    ({"utc_min": -3, "utc_max": 3}, 0, MATCH),
    ({"utc_min": 1, "utc_max": 1}, 0, NO_MATCH),   # aligned with CET, candidate at UTC+0
    ({"utc_min": 1, "utc_max": 1}, 1, MATCH),      # ... accepted with one hour of tolerance
    ({"utc_min": -8, "utc_max": -5}, 2, NO_MATCH),
    (None, 3, UNKNOWN),
])
def test_timezone_criterion_measures_distance_to_the_window(tz, tolerance, outcome):
    f = SearchFilter(utc_offset=0, tz_tolerance_h=tolerance)
    assert check(sheet(timezone=tz), f) == {"timezone": outcome}


# ---------------------------------------------------------------- combination

def test_unset_criteria_are_not_applied():
    assert check(sheet(), SearchFilter()) == {}
    assert matches(sheet(), SearchFilter())


def test_unknown_is_dropped_unless_asked_and_no_match_always_wins():
    no_pay = sheet(eligibility={"regions": ["WORLDWIDE"]})
    f = SearchFilter(min_annual_usd=50_000, country="SN")
    assert not matches(no_pay, f)
    assert matches(no_pay, f.model_copy(update={"include_unknown": True}))

    excluded = sheet(pay={"min": 200_000, **USD_YEAR}, eligibility={"countries": ["US"]})
    assert not matches(excluded, f.model_copy(update={"include_unknown": True}))


def test_search_keeps_input_order():
    sheets = [
        sheet(eligibility={"regions": ["WORLDWIDE"]}),
        sheet(eligibility={"countries": ["US"]}),
        sheet(eligibility={"countries": ["SN", "FR"]}),
    ]
    assert search(sheets, SearchFilter(country="SN")) == [sheets[0], sheets[2]]


@pytest.mark.parametrize("bad", [
    {"country": "SEN"},
    {"country": "S1"},
    {"min_annual_usd": -1},
    {"utc_offset": 15},
    {"tz_tolerance_h": -1},
    {"salary": 100},
])
def test_invalid_filter_is_rejected(bad):
    with pytest.raises(ValidationError):
        SearchFilter(**bad)


def test_filter_properties_on_generated_listings():
    sheets = [normalise(RawFacts.model_validate(x.labels)) for x in synth.generate(300, "test", 11)]
    f = SearchFilter(min_annual_usd=60_000, country="SN", utc_offset=0, tz_tolerance_h=2)

    strict = search(sheets, f)
    lenient = search(sheets, f.model_copy(update={"include_unknown": True}))
    assert 0 < len(strict) < len(lenient) < len(sheets)
    assert all(s in lenient for s in strict)
    # Adding a criterion never widens the result.
    assert len(strict) <= len(search(sheets, f.model_copy(update={"utc_offset": None})))
    for s in strict:
        assert verdict(s, "SN") in ("eligible", "preferred")
        assert set(check(s, f).values()) == {MATCH}
