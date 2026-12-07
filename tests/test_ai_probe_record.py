"""The AI probe's record must be reproducible, not just scored.

Reviewer (2026-11-20): "preserve every raw model response, prompt, artifact
hash, scorer version and per-marker decision alongside the summary metrics."
Earlier runs stored a 600-character head and a 1,200-character algorithm
excerpt, which made a surprising score impossible to re-examine afterwards.

These tests monkeypatch the model call, so they are offline and deterministic:
no network, no CLI, no artefact build.
"""
import json


from pydeobsbench import ai_probe


TARGET = {
    "names": ["reconcile", "compute_audit_signature"],
    "secrets": ["fixture_api_token"],
    "algorithms": ("reconcile: delta = counted - ledger_count; "
                   "ok = (delta == 0)"),
}


def _fake_call(payload, status=0):
    def _call(prompt, timeout=0, retries=3):
        _call.prompts.append(prompt)
        _call.last_prompt = prompt
        if status:
            return {"error": "exhausted", "detail": "boom"}
        return {"content": json.dumps(payload)}
    _call.prompts = []
    _call.last_prompt = ""
    return _call


def test_the_record_carries_the_raw_response_and_hashes(monkeypatch):
    answer = {
        "names": ["reconcile"],
        "algorithm": "it reconciles stock counts against a ledger",
        "secrets": [],
    }
    fake = _fake_call(answer)
    monkeypatch.setattr(ai_probe, "call", fake)
    record = ai_probe.probe_ai(TARGET, "artefact text " * 100)

    assert record["measurement_failed"] is False
    # the full response, not a truncated head
    assert json.loads(record["raw_response"]) == answer
    # hashes that let a rerun prove it saw the same inputs
    assert len(record["prompt_sha256"]) == 64
    assert len(record["artefact_sha256"]) == 64
    assert record["artefact_chars_sent"] == len("artefact text " * 100)
    # the scorer identifies itself, so a metric change is not a model change
    assert record["scorer"].startswith("pydeobsbench.ai_probe/")
    # per-marker decisions, not just totals
    assert record["per_marker"]["names_hit"] == ["reconcile"]
    assert isinstance(record["per_marker"]["loader_terms_matched"], list)


def test_the_prompt_hash_covers_what_was_actually_sent(monkeypatch):
    fake = _fake_call({"names": [], "algorithm": "", "secrets": []})
    monkeypatch.setattr(ai_probe, "call", fake)
    record = ai_probe.probe_ai(TARGET, "abcd" * 10)
    import hashlib
    expected = hashlib.sha256(
        fake.prompts[0].encode("utf-8", "replace")).hexdigest()
    assert record["prompt_sha256"] == expected, (
        "the recorded hash must be over the prompt the model received")


def test_large_artefact_is_sent_complete_including_its_tail(monkeypatch):
    """LA-1092: input coverage is complete-artifact, not a 60k head.

    Positive control: a marker after the old 60,000-character cutoff appears in
    the exact prompt handed to the model.  Negative control: the record must not
    claim truncation and the sent-character count must cover the tail marker too.
    """
    fake = _fake_call({"names": [], "algorithm": "", "secrets": []})
    monkeypatch.setattr(ai_probe, "call", fake)
    tail_marker = "TAIL_ONLY_RECOVERY_SURFACE"
    artefact = ("x" * 70000) + tail_marker
    record = ai_probe.probe_ai(TARGET, artefact)
    assert tail_marker in fake.prompts[0]
    assert record["truncated"] is False
    assert record["artefact_chars_sent"] == len(artefact)
    import hashlib
    assert record["artefact_sha256"] == hashlib.sha256(
        artefact.encode()).hexdigest(), (
        "the artefact hash must describe the whole artefact, so a rerun can "
        "tell 'same input' from 'same truncated window'")


def test_a_failed_call_is_reported_not_scored(monkeypatch):
    monkeypatch.setattr(ai_probe, "call", _fake_call({}, status=1))
    record = ai_probe.probe_ai(TARGET, "text")
    assert record["measurement_failed"] is True
    assert "error" in record


def test_no_credentials_appear_in_the_record(monkeypatch):
    """The record must never carry a real credential, only fixture values."""
    fake = _fake_call({"names": [], "algorithm": "", "secrets": []})
    monkeypatch.setattr(ai_probe, "call", fake)
    record = ai_probe.probe_ai(TARGET, "text")
    blob = json.dumps(record)
    for shape in ("sk_live_", "pg_prod_", "wt_live_"):
        assert shape not in blob, (
            "the probe record carries a credential-shaped literal (%r); "
            "fixtures must use fixture_* names" % shape)
