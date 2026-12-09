"""Engine registry."""

from __future__ import annotations

from functools import lru_cache

from jobfacts.extractors.base import Extraction, ExtractionError, Extractor, parse_output
from jobfacts.extractors.hybrid import HybridExtractor
from jobfacts.extractors.llm_api import ApiLLMExtractor
from jobfacts.extractors.local_hf import LocalHFExtractor
from jobfacts.extractors.rules import RulesExtractor

ENGINE_ORDER = ["hybrid", "local", "api", "rules"]

__all__ = [
    "ApiLLMExtractor", "ENGINE_ORDER", "Extraction", "ExtractionError", "Extractor", "HybridExtractor",
    "LocalHFExtractor", "RulesExtractor", "get_engines", "parse_output",
]


@lru_cache(maxsize=1)
def get_engines() -> dict[str, Extractor]:
    local, api = LocalHFExtractor(), ApiLLMExtractor()
    return {"rules": RulesExtractor(), "api": api, "local": local, "hybrid": HybridExtractor(local, api)}
