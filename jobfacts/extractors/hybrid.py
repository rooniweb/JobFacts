"""Hybrid router: the fine-tuned model by default, the API only when it is unsure.

Fallback triggers: the primary engine is unavailable or fails, returns invalid JSON or a
schema violation, or reports a confidence below the threshold.
"""

from __future__ import annotations

import os

from jobfacts.extractors.base import Extraction, ExtractionError, Extractor


class HybridExtractor(Extractor):
    name = "hybrid"

    def __init__(self, primary: Extractor, fallback: Extractor, threshold: float | None = None):
        self.primary = primary
        self.fallback = fallback
        self.threshold = threshold if threshold is not None else float(os.getenv("HYBRID_THRESHOLD", "0.90"))
        self.model_id = f"{primary.model_id} | fallback {fallback.model_id}"

    def available(self) -> tuple[bool, str]:
        p_ok, p_reason = self.primary.available()
        f_ok, f_reason = self.fallback.available()
        if p_ok and f_ok:
            return True, ""
        if not p_ok and not f_ok:
            return False, f"Needs the local and API engines. {p_reason} {f_reason}".strip()
        return False, f"Needs both engines. {p_reason or f_reason}"

    def _extract(self, text: str) -> Extraction:
        first = self.primary.extract(text)
        confident = first.ok and (first.confidence is None or first.confidence >= self.threshold)
        if confident:
            first.engine = self.name
            return first
        second = self.fallback.extract(text)
        second.engine = self.name
        second.fallback = True
        second.latency_ms += first.latency_ms
        if not second.ok:
            reason = first.error or f"confidence {first.confidence:.2f} below {self.threshold}"
            raise ExtractionError(second.error_kind or "engine_error",
                                  f"primary: {reason}; fallback: {second.error}")
        return second
