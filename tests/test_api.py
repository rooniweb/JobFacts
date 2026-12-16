import pytest
from fastapi.testclient import TestClient

from jobfacts.api import app as app_module
from jobfacts.store import Store

LISTING = (
    "Senior Data Engineer — Acme\n\nAbout us\nWe build things.\n\nThe details\n- Location: Remote (worldwide)\n"
    "- Full-time\n- Salary: $120,000 - $150,000 per year\n\nContact jane.doe@example.com or +1 555 0123 4567."
)


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "_store", Store(str(tmp_path / "t.db")))
    monkeypatch.setenv("ADMIN_TOKEN", "test-token")
    return TestClient(app_module.app)


def test_health_and_engines(client):
    assert client.get("/api/health").json()["status"] == "ok"
    engines = {e["name"]: e for e in client.get("/api/engines").json()}
    assert engines["rules"]["available"] is True
    assert set(engines) == {"rules", "api", "local", "hybrid"}


def test_extract_with_rules_redacts_and_does_not_store_text(client):
    r = client.post("/api/extract", json={"text": LISTING, "engine": "rules"})
    assert r.status_code == 200
    body = r.json()
    assert body["facts"]["pay"]["min"] == 120000
    assert body["facts"]["pay_annual_usd"]["max"] == 150000
    assert body["facts"]["eligibility_scope"] == "worldwide"
    assert body["redactions"] == {"email": 1, "phone": 1}
    assert app_module._store.stored_text(body["listing_hash"]) is None  # privacy by default


def test_extract_store_true_keeps_redacted_text_only(client):
    body = client.post("/api/extract", json={"text": LISTING, "engine": "rules", "store": True}).json()
    stored = app_module._store.stored_text(body["listing_hash"])
    assert stored and "jane.doe" not in stored and "[EMAIL]" in stored


@pytest.mark.parametrize("payload,status", [
    ({"text": "too short", "engine": "rules"}, 422),
    ({"text": LISTING, "engine": "nope"}, 422),
    ({"text": LISTING, "engine": "api"}, 503),
    ({"text": "x" * 20001, "engine": "rules"}, 422),
])
def test_extract_errors(client, monkeypatch, payload, status):
    monkeypatch.delenv("LLM_API_MODEL", raising=False)
    assert client.post("/api/extract", json=payload).status_code == status


def test_compare_collects_errors_per_engine(client):
    out = client.post("/api/compare", json={"text": LISTING, "engines": ["rules", "api"]}).json()["results"]
    assert out[0]["engine"] == "rules" and out[0]["facts"]
    assert out[1]["status"] == 503


def test_eligibility_endpoint(client):
    facts = client.post("/api/extract", json={"text": LISTING, "engine": "rules"}).json()["facts"]
    assert client.post("/api/eligibility", json={"facts": facts, "country": "sn"}).json()["verdict"] == "eligible"


def test_eligibility_with_nothing_stated_is_unknown(client):
    r = client.post("/api/eligibility", json={"facts": {}, "country": "SN"})
    assert r.status_code == 200 and r.json() == {"country": "SN", "verdict": "unknown"}


@pytest.mark.parametrize("facts,where", [
    ({"eligibility": {"regions": ["MARS"]}}, "eligibility.regions.0"),
    ({"eligibility": "everyone"}, "eligibility"),
    ({"pay": {"min": "a lot"}}, "pay.min"),
    ({"eligibility": {"countries": ["Senegal"]}}, "eligibility.countries"),
    ({"languages": 1}, "languages"),
])
def test_eligibility_rejects_facts_outside_the_schema(client, facts, where):
    r = client.post("/api/eligibility", json={"facts": facts, "country": "SN"})
    assert r.status_code == 422  # client error, not a 500
    assert where in r.json()["detail"]


@pytest.mark.parametrize("country", ["S1", "1N", "s-", "SEN", "S"])
def test_eligibility_rejects_malformed_country(client, country):
    r = client.post("/api/eligibility", json={"facts": {}, "country": country})
    assert r.status_code == 422


def test_feedback_and_admin_erasure(client):
    h = client.post("/api/extract", json={"text": LISTING, "engine": "rules", "store": True}).json()["listing_hash"]
    assert client.post("/api/feedback", json={"listing_hash": h, "field": "remote", "predicted": None,
                                              "correct": "fully_remote"}).status_code == 200
    assert client.post("/api/feedback", json={"listing_hash": h, "field": "remote", "predicted": None,
                                              "correct": "my name is Jane"}).status_code == 422
    assert client.post("/api/feedback", json={"listing_hash": h, "field": "salary", "correct": 1}).status_code == 422
    assert client.get("/api/admin/feedback").status_code == 401
    auth = {"Authorization": "Bearer test-token"}
    assert len(client.get("/api/admin/feedback", headers=auth).json()) == 1
    assert client.delete(f"/api/admin/listings/{h}", headers=auth).json() == {"deleted": 1}
    assert client.get("/api/admin/feedback", headers=auth).json() == []
    assert app_module._store.stored_text(h) is None


def test_samples_and_evaluations(client):
    samples = client.get("/api/samples").json()
    assert 2 <= len(samples) <= 10 and {s["lang"] for s in samples} == {"en", "fr"}
    ev = client.get("/api/evaluations").json()
    assert "reports" in ev and "not_measured" in ev


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "JobFacts" in r.text


def test_serverless_hosts_use_tmp_for_sqlite(monkeypatch):
    from jobfacts.store import default_db_path

    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    assert default_db_path() == "/tmp/jobfacts.db"
    monkeypatch.delenv("VERCEL")
    assert default_db_path().endswith("data/jobfacts.db")
