import json

import pytest

from jobfacts import dataset, evaluation, prompts, synth
from jobfacts.extractors import RulesExtractor
from jobfacts.schema import RawFacts


@pytest.fixture(scope="module")
def data():
    return synth.build({"train": 600, "test": 200})


def test_generation_is_deterministic():
    a = [x.to_dict() for x in synth.generate(30, "train", 1)]
    b = [x.to_dict() for x in synth.generate(30, "train", 1)]
    assert a == b


def test_labels_validate(data):
    for split in data.values():
        for x in split:
            RawFacts.model_validate(x.labels)


def test_held_out_forms_never_in_train(data):
    assert all(not x.held_out_forms for x in data["train"])
    train_forms = {f for x in data["train"] for f in x.forms}
    assert not {f for f in train_forms if f.endswith("_ho")}
    assert sum(1 for x in data["test"] if x.held_out_forms) > 0


def test_no_text_overlap_between_splits(data):
    train = {x.text for x in data["train"]}
    assert not any(x.text in train for x in data["test"])


def test_contacts_are_fictional(data):
    import re

    for x in data["train"] + data["test"]:
        for email in re.findall(r"[\w.+-]+@[\w.-]+", x.text):
            assert email.rstrip(".").endswith("@example.com")
        for phone in re.findall(r"\+\d[\d ]{8,}", x.text):
            assert phone.startswith("+1 555 01")  # reserved fictional range


def test_both_languages_present(data):
    langs = {x.lang for x in data["train"]}
    assert langs == {"en", "fr"}


def test_chat_format_targets_exact_labels(data):
    rec = data["train"][0].to_dict()
    chat = dataset.to_chat(rec)
    assert [m["role"] for m in chat["messages"]] == ["system", "user", "assistant"]
    assert chat["messages"][0]["content"] == prompts.SYSTEM_PROMPT
    assert json.loads(chat["messages"][2]["content"]) == rec["labels"]
    assert "@example.com" not in chat["messages"][1]["content"]  # redacted like at inference time


def test_gold_scores_perfectly(data):
    recs = [x.to_dict() for x in data["test"]]
    preds = {r["id"]: {"raw": r["labels"], "latency_ms": 1.0} for r in recs}
    m = evaluation.score(recs, preds, engine="gold", model_id="gold", dataset="t")["metrics"]
    assert m["all_correct"] == 1.0 and m["eligibility_verdict_accuracy"] == 1.0 and m["eligibility_f1"] == 1.0


def test_missing_and_invalid_predictions_count_as_errors(data):
    recs = [x.to_dict() for x in data["test"][:3]]
    preds = {recs[0]["id"]: {"raw": None, "error_kind": "invalid_json"},
             recs[1]["id"]: {"raw": {"remote": "sometimes"}}}
    rep = evaluation.score(recs, preds, engine="x", model_id="x", dataset="t")
    assert rep["metrics"]["valid_json"] == 0.0
    assert rep["errors"] == {"invalid_json": 1, "schema": 1, "missing": 1}


def test_pay_tolerance():
    gold = RawFacts.model_validate({"pay": {"min": 100000, "max": 120000, "currency": "USD", "period": "year"}})
    close = RawFacts.model_validate({"pay": {"min": 100500, "max": 120000, "currency": "USD", "period": "year"}})
    far = RawFacts.model_validate({"pay": {"min": 110000, "max": 120000, "currency": "USD", "period": "year"}})
    assert evaluation.field_correct("pay", close, gold)
    assert not evaluation.field_correct("pay", far, gold)


def test_rules_baseline_fits_seen_phrasings(data):
    """Rules were written from training phrasings: they must be near perfect on those."""
    recs = [x.to_dict() for x in data["train"][:300]]
    rep = evaluation.score(recs, evaluation.run_engine(RulesExtractor(), recs), engine="rules", model_id="r", dataset="t")
    assert rep["metrics"]["all_correct"] >= 0.97


def test_markdown_table(data):
    recs = [x.to_dict() for x in data["test"][:5]]
    preds = {r["id"]: {"raw": r["labels"], "latency_ms": 1.0} for r in recs}
    rep = evaluation.score(recs, preds, engine="gold", model_id="gold", dataset="t")
    table = evaluation.markdown_table([rep])
    assert table.count("\n") == 2 and "| gold |" in table
