"""Evaluation harness, identical for every engine (TRD §7)."""

from __future__ import annotations

import json
import math
import os
import statistics
import subprocess
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from jobfacts.geo import PROBE_COUNTRIES
from jobfacts.normalize import annual_pay, verdict
from jobfacts.schema import FIELDS, RawFacts

TOL = 0.01  # 1 % relative tolerance on amounts


def _close(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(a, b, rel_tol=TOL, abs_tol=0.01)


def field_correct(field: str, pred: RawFacts, gold: RawFacts) -> bool:
    p, g = getattr(pred, field), getattr(gold, field)
    if field == "pay":
        if p is None or g is None:
            return p is None and g is None
        return _close(p.min, g.min) and _close(p.max, g.max) and p.currency == g.currency and p.period == g.period
    if field == "timezone":
        if p is None or g is None:
            return p is None and g is None
        return _close(p.utc_min, g.utc_min) and _close(p.utc_max, g.utc_max)
    if field == "eligibility":
        return _elig_items(pred) == _elig_items(gold)
    if field == "languages":
        return set(p) == set(g)
    return p == g


def _elig_items(r: RawFacts) -> set[str]:
    e = r.eligibility
    return ({f"R:{x}" for x in e.regions} | {f"C:{x}" for x in e.countries}
            | {f"X:{x}" for x in e.excluded_countries} | {f"P:{x}" for x in e.preferred_countries})


def annual_correct(pred: RawFacts, gold: RawFacts) -> bool:
    p, g = annual_pay(pred), annual_pay(gold)
    if p is None or g is None:
        return p is None and g is None
    return _close(p.min, g.min) and _close(p.max, g.max)


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * q
    f, c = math.floor(k), math.ceil(k)
    return round(s[f] + (s[c] - s[f]) * (k - f), 2)


def _git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              check=True, cwd=os.path.dirname(__file__)).stdout.strip()
    except Exception:  # noqa: BLE001
        return None


def score(
    records: list[dict],
    predictions: dict[str, dict],
    *,
    engine: str,
    model_id: str,
    dataset: str,
    price_in: float | None = None,
    price_out: float | None = None,
    gpu_price_per_hour: float | None = None,
) -> dict[str, Any]:
    """Score predictions against gold records.

    ``predictions`` maps listing id to a dict with keys ``raw`` (dict or None), ``latency_ms``,
    ``error_kind`` and optionally ``prompt_tokens`` / ``completion_tokens``.
    """
    n = len(records)
    field_hits: Counter = Counter()
    annual_hits = verdict_hits = verdict_total = all_hits = valid = 0
    tp = fp = fn = 0
    errors: Counter = Counter()
    latencies: list[float] = []
    tokens_in: list[int] = []
    tokens_out: list[int] = []
    group = defaultdict(lambda: [0, 0])  # name -> [correct, total]
    field_by_form = defaultdict(lambda: [0, 0])
    failures: list[dict] = []

    for rec in records:
        gold = RawFacts.model_validate(rec["labels"])
        pred_entry = predictions.get(rec["id"], {"raw": None, "error_kind": "missing"})
        if pred_entry.get("latency_ms") is not None:
            latencies.append(float(pred_entry["latency_ms"]))
        if pred_entry.get("prompt_tokens") is not None:
            tokens_in.append(int(pred_entry["prompt_tokens"]))
        if pred_entry.get("completion_tokens") is not None:
            tokens_out.append(int(pred_entry["completion_tokens"]))
        pred = None
        if pred_entry.get("raw") is not None:
            try:
                pred = RawFacts.model_validate(pred_entry["raw"])
            except Exception:  # noqa: BLE001
                errors["schema"] += 1
        else:
            errors[pred_entry.get("error_kind") or "unknown"] += 1

        held = bool(rec.get("held_out_forms"))
        if pred is None:
            fn += len(_elig_items(gold))
            verdict_total += len(PROBE_COUNTRIES)
            for name in (f"lang:{rec['lang']}", f"held_out:{held}"):
                group[name][1] += 1
            continue
        valid += 1
        ok_all = True
        for f in FIELDS:
            hit = field_correct(f, pred, gold)
            field_hits[f] += hit
            ok_all &= hit
            for form in rec.get("forms", []):
                if form.split("_")[0] in _FORM_PREFIX.get(f, ()):
                    field_by_form[f"{f}:{'held_out' if form.endswith('_ho') else 'seen'}"][0] += hit
                    field_by_form[f"{f}:{'held_out' if form.endswith('_ho') else 'seen'}"][1] += 1
            if not hit and len(failures) < 25:
                failures.append({"id": rec["id"], "field": f, "gold": getattr(gold, f) and _dump(getattr(gold, f)),
                                 "pred": getattr(pred, f) and _dump(getattr(pred, f))})
        annual_hits += annual_correct(pred, gold)
        all_hits += ok_all
        gi, pi = _elig_items(gold), _elig_items(pred)
        tp += len(gi & pi)
        fp += len(pi - gi)
        fn += len(gi - pi)
        for c in PROBE_COUNTRIES:
            verdict_hits += verdict(pred, c) == verdict(gold, c)
            verdict_total += 1
        for name in (f"lang:{rec['lang']}", f"held_out:{held}"):
            group[name][0] += ok_all
            group[name][1] += 1

    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0

    cost = None
    if price_in is not None and price_out is not None and tokens_in:
        cost = round((statistics.mean(tokens_in) * price_in + statistics.mean(tokens_out or [0]) * price_out) / 1e6 * 1000, 4)
    elif engine == "rules":
        cost = 0.0
    elif gpu_price_per_hour is not None and latencies:
        cost = round(statistics.mean(latencies) / 1000 / 3600 * gpu_price_per_hour * 1000, 4)

    r = lambda x: round(x, 4)  # noqa: E731
    return {
        "engine": engine,
        "model_id": model_id,
        "dataset": dataset,
        "n": n,
        "git_commit": _git_commit(),
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "metrics": {
            "valid_json": r(valid / n) if n else 0.0,
            "field_accuracy": {f: r(field_hits[f] / n) for f in FIELDS},
            "pay_annual_usd_accuracy": r(annual_hits / n),
            "eligibility_f1": r(f1),
            "eligibility_verdict_accuracy": r(verdict_hits / verdict_total) if verdict_total else 0.0,
            "all_correct": r(all_hits / n),
            "latency_ms": {
                "p50": _pct(latencies, 0.5), "p95": _pct(latencies, 0.95),
                "mean": round(statistics.mean(latencies), 2) if latencies else None,
            },
            "cost_per_1k_usd": cost,
        },
        "groups": {k: {"all_correct": r(v[0] / v[1]), "n": v[1]} for k, v in sorted(group.items()) if v[1]},
        "field_by_form": {k: {"accuracy": r(v[0] / v[1]), "n": v[1]} for k, v in sorted(field_by_form.items()) if v[1]},
        "errors": dict(errors),
        "failures": failures,
    }


# Map a field to the prefixes of the generator form names that express it.
_FORM_PREFIX = {
    "pay": ("pay",), "eligibility": ("elig",), "timezone": ("tz",), "employment_type": ("emp",),
    "remote": ("rem",), "languages": ("lang",), "visa_sponsorship": ("visa",),
}


def _dump(v: Any) -> Any:
    return v.model_dump(mode="json") if hasattr(v, "model_dump") else v


def run_engine(extractor, records: Iterable[dict]) -> dict[str, dict]:
    from jobfacts.pii import redact

    out: dict[str, dict] = {}
    for rec in records:
        res = extractor.extract(redact(rec["text"]).text)
        out[rec["id"]] = {
            "raw": res.raw.canonical() if res.raw else None,
            "latency_ms": round(res.latency_ms, 3),
            "error_kind": res.error_kind,
            "prompt_tokens": res.prompt_tokens,
            "completion_tokens": res.completion_tokens,
            "served_by": res.served_by,
            "fallback": res.fallback,
        }
    return out


def load_predictions(path: str) -> dict[str, dict]:
    with open(path, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    return {row["id"]: row for row in rows}


def save_predictions(path: str, predictions: dict[str, dict]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for i, p in predictions.items():
            f.write(json.dumps({"id": i, **p}, ensure_ascii=False) + "\n")


def markdown_table(reports: list[dict]) -> str:
    head = ("| Engine | Model | n | Valid JSON | Pay | Eligibility verdict | Eligibility F1 | All fields | "
            "p50 ms | p95 ms | $ / 1k listings |\n|---|---|---|---|---|---|---|---|---|---|---|")
    rows = []
    for rep in reports:
        m = rep["metrics"]
        pct = lambda x: f"{x * 100:.1f} %"  # noqa: E731
        cost = m["cost_per_1k_usd"]
        rows.append(
            f"| {rep['engine']} | {rep['model_id']} | {rep['n']} | {pct(m['valid_json'])} | "
            f"{pct(m['field_accuracy']['pay'])} | {pct(m['eligibility_verdict_accuracy'])} | "
            f"{pct(m['eligibility_f1'])} | {pct(m['all_correct'])} | {m['latency_ms']['p50']} | "
            f"{m['latency_ms']['p95']} | {'—' if cost is None else cost} |"
        )
    return "\n".join([head, *rows])
