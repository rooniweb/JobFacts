"""Engine backed by any OpenAI-compatible chat completions endpoint.

Works with OpenAI, Azure OpenAI (via a compatible proxy), Ollama, vLLM or a LiteLLM proxy.
Structured output is requested with a JSON schema; servers that do not support it are
retried once in plain JSON mode. Output is always validated by Pydantic.
"""

from __future__ import annotations

import os
import time

import httpx

from jobfacts import prompts
from jobfacts.extractors.base import Extraction, ExtractionError, Extractor, parse_output
from jobfacts.schema import raw_json_schema


class ApiLLMExtractor(Extractor):
    name = "api"

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float = 60.0,
        client: httpx.Client | None = None,
    ):
        self.base_url = (base_url or os.getenv("LLM_API_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("LLM_API_KEY", "")
        self.model = model or os.getenv("LLM_API_MODEL", "")
        self.model_id = self.model or "unconfigured"
        self.timeout = timeout
        self._client = client
        self._json_schema_supported = True

    def _is_local(self) -> bool:
        return any(h in self.base_url for h in ("localhost", "127.0.0.1", "ollama", ":11434", ":8000"))

    def available(self) -> tuple[bool, str]:
        if not self.model:
            return False, "Set LLM_API_MODEL (and LLM_API_KEY) to enable the API engine."
        if not self.api_key and not self._is_local():
            return False, "Set LLM_API_KEY to enable the API engine."
        return True, ""

    def _post(self, payload: dict) -> httpx.Response:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        client = self._client or httpx.Client(timeout=self.timeout)
        try:
            return client.post(f"{self.base_url}/chat/completions", json=payload, headers=headers)
        finally:
            if self._client is None:
                client.close()

    def _payload(self, text: str, schema_mode: bool) -> dict:
        payload = {"model": self.model, "messages": prompts.messages(text), "temperature": 0}
        if schema_mode:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "raw_facts", "schema": raw_json_schema(), "strict": False},
            }
        else:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def _extract(self, text: str) -> Extraction:
        ok, reason = self.available()
        if not ok:
            raise ExtractionError("not_configured", reason)
        start = time.perf_counter()
        try:
            resp = self._post(self._payload(text, self._json_schema_supported))
            if resp.status_code == 400 and self._json_schema_supported and "response_format" in resp.text:
                self._json_schema_supported = False
                resp = self._post(self._payload(text, False))
        except httpx.HTTPError as e:
            raise ExtractionError("engine_error", f"request failed: {type(e).__name__}") from e
        if resp.status_code >= 400:
            raise ExtractionError("engine_error", f"provider returned HTTP {resp.status_code}")
        try:
            body = resp.json()
            content = body["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise ExtractionError("engine_error", "unexpected provider response") from e
        latency = (time.perf_counter() - start) * 1000
        raw = parse_output(content)
        usage = body.get("usage") or {}
        return Extraction(
            raw, self.name, self.name, self.model_id, latency,
            prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"),
            output_text=content,
        )
