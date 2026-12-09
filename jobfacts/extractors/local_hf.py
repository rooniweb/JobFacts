"""Engine backed by a small open-source model with a QLoRA adapter (transformers + peft).

Heavy imports are lazy so the service starts without PyTorch when this engine is disabled.
The confidence score is the mean probability of the generated tokens; the hybrid router uses
it to decide when to fall back to the API engine.
"""

from __future__ import annotations

import importlib.util
import math
import os
import time
from pathlib import Path

from jobfacts import prompts
from jobfacts.extractors.base import Extraction, ExtractionError, Extractor, parse_output

DEFAULT_BASE_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"


class LocalHFExtractor(Extractor):
    name = "local"

    def __init__(self, base_model: str | None = None, adapter_path: str | None = None, max_new_tokens: int = 384):
        self.base_model = base_model or os.getenv("LOCAL_BASE_MODEL", DEFAULT_BASE_MODEL)
        self.adapter_path = adapter_path if adapter_path is not None else os.getenv("LOCAL_ADAPTER_PATH", "")
        self.max_new_tokens = max_new_tokens
        adapter = Path(self.adapter_path).name if self.adapter_path else "base"
        self.model_id = f"{self.base_model.split('/')[-1]}+{adapter}"
        self._model = None
        self._tokenizer = None

    def available(self) -> tuple[bool, str]:
        missing = [m for m in ("torch", "transformers", "peft") if importlib.util.find_spec(m) is None]
        if missing:
            return False, f"Install the training extras ({', '.join(missing)} missing): pip install -r requirements-train.txt"
        if not self.adapter_path:
            return False, "Set LOCAL_ADAPTER_PATH to the fine-tuned LoRA adapter folder."
        if not Path(self.adapter_path).exists():
            return False, f"Adapter folder not found: {self.adapter_path}"
        return True, ""

    def _load(self) -> None:  # pragma: no cover - needs model weights
        if self._model is not None:
            return
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self._tokenizer = AutoTokenizer.from_pretrained(self.base_model)
        dtype = torch.float16 if torch.cuda.is_available() else torch.float32
        import transformers

        dtype_kw = "dtype" if int(transformers.__version__.split(".")[0]) >= 5 else "torch_dtype"
        model = AutoModelForCausalLM.from_pretrained(self.base_model, device_map="auto", **{dtype_kw: dtype})
        self._model = PeftModel.from_pretrained(model, self.adapter_path).eval()

    def generate(self, text: str) -> tuple[str, float, int, int]:  # pragma: no cover - needs model weights
        import torch

        self._load()
        tok, model = self._tokenizer, self._model
        prompt = tok.apply_chat_template(prompts.messages(text), tokenize=False, add_generation_prompt=True)
        inputs = tok(prompt, return_tensors="pt").to(model.device)
        with torch.no_grad():
            out = model.generate(
                **inputs, max_new_tokens=self.max_new_tokens, do_sample=False,
                output_scores=True, return_dict_in_generate=True, pad_token_id=tok.eos_token_id,
            )
        new_tokens = out.sequences[0, inputs["input_ids"].shape[1]:]
        logprobs = []
        for step, token_id in enumerate(new_tokens):
            if step >= len(out.scores):
                break
            logprobs.append(torch.log_softmax(out.scores[step][0].float(), dim=-1)[token_id].item())
        text_out = tok.decode(new_tokens, skip_special_tokens=True)
        return text_out, mean_probability(logprobs), int(inputs["input_ids"].shape[1]), int(len(new_tokens))

    def _extract(self, text: str) -> Extraction:
        ok, reason = self.available()
        if not ok:
            raise ExtractionError("not_configured", reason)
        start = time.perf_counter()
        try:
            output, confidence, n_in, n_out = self.generate(text)
        except ExtractionError:
            raise
        except Exception as e:  # noqa: BLE001 - surface any runtime failure as an engine error
            raise ExtractionError("engine_error", f"local generation failed: {type(e).__name__}") from e
        latency = (time.perf_counter() - start) * 1000
        raw = parse_output(output)
        return Extraction(raw, self.name, self.name, self.model_id, latency, confidence=confidence,
                          prompt_tokens=n_in, completion_tokens=n_out, output_text=output)


def mean_probability(logprobs: list[float]) -> float:
    """Geometric-mean token probability, in [0, 1]."""
    if not logprobs:
        return 0.0
    return math.exp(sum(logprobs) / len(logprobs))
