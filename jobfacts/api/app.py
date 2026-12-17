"""FastAPI service: extraction API and static web demo."""

from __future__ import annotations

import hmac
import json
import logging
import os
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from jobfacts import __version__, dataset, synth
from jobfacts.extractors import ENGINE_ORDER, Extraction, get_engines
from jobfacts.normalize import normalise, verdict
from jobfacts.pii import redact
from jobfacts.schema import FIELDS, RawFacts
from jobfacts.store import Store

ROOT = Path(__file__).resolve().parent.parent.parent
WEB = Path(__file__).resolve().parent.parent / "web"
RESULTS = ROOT / "results"
MIN_CHARS, MAX_CHARS = 50, 20_000

log = logging.getLogger("jobfacts")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

app = FastAPI(title="JobFacts", version=__version__, description="Pay & eligibility extraction for remote job listings.")
_store: Store | None = None


def store() -> Store:
    global _store
    if _store is None:
        _store = Store()
    return _store


class ExtractRequest(BaseModel):
    text: str = Field(min_length=MIN_CHARS, max_length=MAX_CHARS)
    engine: str = "rules"
    store: bool = False


class CompareRequest(BaseModel):
    text: str = Field(min_length=MIN_CHARS, max_length=MAX_CHARS)
    engines: list[str] | None = None


class EligibilityRequest(BaseModel):
    facts: dict[str, Any]
    country: str = Field(min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$")


class FeedbackRequest(BaseModel):
    listing_hash: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    field: str
    predicted: Any = None
    correct: Any = None


def _response(ext: Extraction, redactions: dict[str, int], listing_hash: str | None) -> dict:
    facts = normalise(ext.raw).model_dump(mode="json") if ext.raw else None
    return {
        "facts": facts,
        "engine": ext.engine,
        "served_by": ext.served_by,
        "model": ext.model_id,
        "latency_ms": round(ext.latency_ms, 2),
        "fallback": ext.fallback,
        "confidence": ext.confidence,
        "redactions": redactions,
        "listing_hash": listing_hash,
    }


def _run(engine_name: str, text: str, *, persist: bool, store_text: bool) -> dict:
    engines = get_engines()
    if engine_name not in engines:
        raise HTTPException(422, f"unknown engine {engine_name!r}")
    engine = engines[engine_name]
    ok, reason = engine.available()
    if not ok:
        raise HTTPException(503, {"engine": engine_name, "error": "not_configured", "message": reason})
    red = redact(text)
    ext = engine.extract(red.text)
    listing_hash = None
    facts = normalise(ext.raw).model_dump(mode="json") if ext.raw else None
    if persist:
        listing_hash = store().save_extraction(red.text, ext, facts, store_text=store_text)
    log.info("extract engine=%s served_by=%s ok=%s latency_ms=%.1f", engine_name, ext.served_by, ext.ok, ext.latency_ms)
    if not ext.ok:
        raise HTTPException(502, {"engine": engine_name, "error": ext.error_kind, "message": ext.error})
    return _response(ext, red.counts, listing_hash)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.get("/api/engines")
def engines() -> list[dict]:
    out = []
    for name in ENGINE_ORDER:
        e = get_engines()[name]
        ok, reason = e.available()
        out.append({"name": name, "available": ok, "reason": reason, "model": e.model_id})
    return out


@app.post("/api/extract")
def extract(req: ExtractRequest) -> dict:
    return _run(req.engine, req.text, persist=True, store_text=req.store)


@app.post("/api/compare")
def compare(req: CompareRequest) -> dict:
    names = req.engines or [e["name"] for e in engines() if e["available"]]
    results = []
    for name in names:
        try:
            results.append(_run(name, req.text, persist=False, store_text=False))
        except HTTPException as e:
            results.append({"engine": name, "error": e.detail, "status": e.status_code})
    return {"results": results}


@app.post("/api/eligibility")
def eligibility(req: EligibilityRequest) -> dict:
    try:
        raw = RawFacts.model_validate({k: req.facts.get(k) for k in FIELDS if k in req.facts})
    except ValidationError as e:
        # Malformed facts are a client error (422), not a server failure.
        where = sorted({".".join(str(p) for p in err["loc"]) for err in e.errors()})
        raise HTTPException(422, f"facts do not match the schema: {', '.join(where)}") from e
    return {"country": req.country.upper(), "verdict": verdict(raw, req.country)}


@app.get("/api/evaluations")
def evaluations() -> dict:
    reports = []
    for p in sorted(RESULTS.glob("report_*.json")):
        rep = json.loads(p.read_text(encoding="utf-8"))
        rep.pop("failures", None)
        reports.append(rep)
    measured = {r["engine"] for r in reports}
    return {"reports": reports, "not_measured": [e for e in ENGINE_ORDER if e not in measured]}


@app.get("/api/samples")
def samples() -> list[dict]:
    """A varied handful of fictional test listings: both languages, each eligibility shape."""
    records = dataset.load("test")
    picks, seen = [], set()
    for r in records:
        e = r["labels"]["eligibility"]
        shape = ("excluded" if e["excluded_countries"] else "preferred" if e["preferred_countries"]
                 else "worldwide" if "WORLDWIDE" in e["regions"] else "region" if e["regions"]
                 else "country" if e["countries"] else None)
        key = (r["lang"], shape)
        if shape is None or not r["labels"]["pay"] or key in seen:
            continue
        seen.add(key)
        title = r["text"].splitlines()[0]
        picks.append({"id": r["id"], "lang": r["lang"], "title": title, "text": r["text"], "labels": r["labels"]})
    return sorted(picks, key=lambda p: (p["lang"], p["id"]))[:10]


@app.post("/api/feedback")
def feedback(req: FeedbackRequest) -> dict:
    if req.field not in FIELDS:
        raise HTTPException(422, f"unknown field {req.field!r}")
    _validate_value(req.field, req.correct)
    return {"id": store().add_feedback(req.listing_hash, req.field, req.predicted, req.correct)}


def _validate_value(field: str, value: Any) -> None:
    """Only schema-typed values are accepted, never free text."""
    try:
        RawFacts.model_validate({field: value})
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"value does not match the type of {field}") from e


def require_admin(authorization: str = Header(default="")) -> None:
    token = os.getenv("ADMIN_TOKEN", "")
    if not token or not hmac.compare_digest(authorization, f"Bearer {token}"):
        raise HTTPException(401, "admin token required")


@app.get("/api/admin/feedback", dependencies=[Depends(require_admin)])
def admin_feedback() -> list[dict]:
    return store().list_feedback()


@app.delete("/api/admin/listings/{listing_hash}", dependencies=[Depends(require_admin)])
def admin_delete(listing_hash: str) -> dict:
    return {"deleted": store().delete_listing(listing_hash)}


@app.get("/api/meta")
def meta() -> dict:
    return {"dataset": synth.DATASET_VERSION, "fields": FIELDS}


app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(WEB / "index.html")
