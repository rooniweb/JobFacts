import json

import httpx
import pytest

from jobfacts.extractors import (
    ApiLLMExtractor,
    Extraction,
    ExtractionError,
    Extractor,
    HybridExtractor,
    LocalHFExtractor,
    RulesExtractor,
    parse_output,
)
from jobfacts.extractors.local_hf import mean_probability
from jobfacts.extractors.rules import extract_eligibility, extract_pay, extract_timezone

GOOD = {"pay": {"min": 6000, "max": 9500, "currency": "USD", "period": "month"}, "remote": "fully_remote",
        "eligibility": {"regions": ["WORLDWIDE"]}, "languages": ["en"]}


# ---------------------------------------------------------------- parsing

def test_parse_output_accepts_fenced_json():
    raw = parse_output("```json\n" + json.dumps(GOOD) + "\n```")
    assert raw.pay.max == 9500


@pytest.mark.parametrize("text,kind", [("no json here", "invalid_json"), ("{not json}", "invalid_json"),
                                       ('{"remote": "sometimes"}', "schema"), ('{"languages": 1}', "schema"),
                                       ('{"eligibility": {"regions": true}}', "schema")])
def test_parse_output_errors(text, kind):
    with pytest.raises(ExtractionError) as e:
        parse_output(text)
    assert e.value.kind == kind


# ---------------------------------------------------------------- rules

def test_rules_pay_variants():
    assert extract_pay("Salary: $6,000 – $9,500 per month") == {"min": 6000, "max": 9500, "currency": "USD", "period": "month"}
    assert extract_pay("Salaire jusqu'à 65 k€ par an") == {"min": None, "max": 65000, "currency": "EUR", "period": "year"}
    assert extract_pay("Compensation: from CAD 45 /hour") == {"min": 45, "max": None, "currency": "CAD", "period": "hour"}
    assert extract_pay("- $1,200 yearly learning budget") is None


def test_rules_eligibility_and_timezone():
    assert extract_eligibility("Remote anywhere except Russia and Iran.")["excluded_countries"] == ["IR", "RU"]
    e = extract_eligibility("Must be based in South Africa or Kenya.")
    assert e["countries"] == ["KE", "ZA"] and e["regions"] == []
    assert extract_timezone("Timezone: between UTC-3 and UTC+2.") == {"utc_min": -3, "utc_max": 2}
    assert extract_timezone("Candidates must be within ±2 hours of CET.") == {"utc_min": -1, "utc_max": 3}


def test_rules_engine_end_to_end():
    res = RulesExtractor().extract("Senior Data Engineer — Acme\n\n- Location: Remote (worldwide)\n- Full-time\n"
                                   "- Salary: $120k - $150k per year\n- Fluent English required.")
    assert res.ok and res.raw.seniority == "senior" and res.raw.employment_type == "full_time"
    assert res.raw.pay.min == 120000 and res.raw.eligibility.regions == ["WORLDWIDE"]


# ---------------------------------------------------------------- API engine (mocked HTTP)

def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def _completion(content: str, usage=None):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}],
                                     "usage": usage or {"prompt_tokens": 900, "completion_tokens": 80}})


def test_api_engine_not_configured_without_model(monkeypatch):
    monkeypatch.delenv("LLM_API_MODEL", raising=False)
    ok, reason = ApiLLMExtractor(api_key="k").available()
    assert not ok and "LLM_API_MODEL" in reason


def test_api_engine_json_schema_request():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        assert request.headers["Authorization"] == "Bearer k"
        return _completion(json.dumps(GOOD))

    eng = ApiLLMExtractor(base_url="https://llm.example/v1", api_key="k", model="m", client=_client(handler))
    res = eng.extract("listing text")
    assert res.ok and res.raw.pay.min == 6000 and res.prompt_tokens == 900
    assert seen["response_format"]["type"] == "json_schema" and seen["temperature"] == 0
    assert seen["messages"][0]["role"] == "system"


def test_api_engine_falls_back_to_json_mode():
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body["response_format"]["type"])
        if body["response_format"]["type"] == "json_schema":
            return httpx.Response(400, text="unsupported response_format")
        return _completion(json.dumps(GOOD))

    eng = ApiLLMExtractor(base_url="http://localhost:11434/v1", api_key="", model="m", client=_client(handler))
    assert eng.available()[0]  # local server: no key needed
    assert eng.extract("x").ok and calls == ["json_schema", "json_object"]


def test_api_engine_maps_errors():
    eng = ApiLLMExtractor(base_url="https://llm.example/v1", api_key="k", model="m",
                          client=_client(lambda r: httpx.Response(500, text="boom")))
    res = eng.extract("x")
    assert not res.ok and res.error_kind == "engine_error"
    eng = ApiLLMExtractor(base_url="https://llm.example/v1", api_key="k", model="m",
                          client=_client(lambda r: _completion("sorry, no json")))
    assert eng.extract("x").error_kind == "invalid_json"
    # a scalar where the schema expects a list is reported as a schema error (hybrid falls back), not raised
    eng = ApiLLMExtractor(base_url="https://llm.example/v1", api_key="k", model="m",
                          client=_client(lambda r: _completion('{"eligibility": {"countries": 5}}')))
    res = eng.extract("x")
    assert not res.ok and res.error_kind == "schema"


# ---------------------------------------------------------------- local engine (no GPU needed)

def test_local_engine_reports_missing_adapter(tmp_path):
    ok, reason = LocalHFExtractor(adapter_path="").available()
    assert not ok


def test_mean_probability():
    assert mean_probability([]) == 0.0
    assert mean_probability([0.0, 0.0]) == 1.0
    assert 0 < mean_probability([-0.1, -0.2]) < 1


# ---------------------------------------------------------------- hybrid router

class Fake(Extractor):
    def __init__(self, name, raw=GOOD, confidence=None, error=None):
        self.name, self.model_id, self._raw, self._conf, self._err = name, name, raw, confidence, error
        self.calls = 0

    def _extract(self, text):
        self.calls += 1
        if self._err:
            raise ExtractionError(self._err, "failed")
        from jobfacts.schema import RawFacts
        return Extraction(RawFacts.model_validate(self._raw), self.name, self.name, self.model_id, 5.0,
                          confidence=self._conf)


def test_hybrid_keeps_confident_primary():
    p, f = Fake("local", confidence=0.97), Fake("api")
    res = HybridExtractor(p, f, threshold=0.9).extract("x")
    assert res.served_by == "local" and not res.fallback and f.calls == 0


def test_hybrid_falls_back_on_low_confidence_or_error():
    p, f = Fake("local", confidence=0.5), Fake("api")
    res = HybridExtractor(p, f, threshold=0.9).extract("x")
    assert res.served_by == "api" and res.fallback and res.engine == "hybrid" and res.latency_ms >= 10
    p2 = Fake("local", error="invalid_json")
    res2 = HybridExtractor(p2, Fake("api"), threshold=0.9).extract("x")
    assert res2.ok and res2.fallback


def test_hybrid_reports_double_failure():
    res = HybridExtractor(Fake("local", error="schema"), Fake("api", error="engine_error")).extract("x")
    assert not res.ok and "fallback" in res.error
