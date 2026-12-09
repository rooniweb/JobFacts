"""Common interface for every extraction engine."""

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass

from pydantic import ValidationError

from jobfacts.schema import RawFacts


class ExtractionError(Exception):
    """Raised when an engine cannot produce valid facts. ``kind`` is machine-readable."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind  # invalid_json | schema | engine_error | not_configured


@dataclass
class Extraction:
    raw: RawFacts | None
    engine: str
    served_by: str
    model_id: str
    latency_ms: float
    fallback: bool = False
    error_kind: str | None = None
    error: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    confidence: float | None = None
    output_text: str | None = None

    @property
    def ok(self) -> bool:
        return self.raw is not None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["raw"] = self.raw.canonical() if self.raw else None
        return d


class Extractor:
    name: str = "base"
    model_id: str = "base"

    def available(self) -> tuple[bool, str]:
        return True, ""

    def _extract(self, text: str) -> Extraction:  # pragma: no cover - interface
        raise NotImplementedError

    def extract(self, text: str) -> Extraction:
        start = time.perf_counter()
        try:
            result = self._extract(text)
        except ExtractionError as e:
            return Extraction(None, self.name, self.name, self.model_id,
                              (time.perf_counter() - start) * 1000, error_kind=e.kind, error=str(e))
        if not result.latency_ms:
            result.latency_ms = (time.perf_counter() - start) * 1000
        return result


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def parse_output(text: str) -> RawFacts:
    """Parse a model's text output into validated RawFacts."""
    s = _FENCE.sub("", (text or "").strip())
    start, end = s.find("{"), s.rfind("}")
    if start == -1 or end <= start:
        raise ExtractionError("invalid_json", "no JSON object in model output")
    try:
        data = json.loads(s[start : end + 1])
    except json.JSONDecodeError as e:
        raise ExtractionError("invalid_json", f"JSON parse error: {e.msg}") from e
    try:
        return RawFacts.model_validate(data)
    except ValidationError as e:
        first = e.errors()[0]
        loc = ".".join(str(x) for x in first.get("loc", ()))
        raise ExtractionError("schema", f"schema violation at {loc or 'root'}: {first.get('msg')}") from e
