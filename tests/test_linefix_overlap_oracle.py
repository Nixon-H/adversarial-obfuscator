"""LA-1093/LA-1094: overlap is a statistic, judge is the oracle.

LA-1093: algorithm_overlap decided recovery by lexical overlap after
blocklists; a response describing the wrong construction scored high.
The semantic judge verdict (algorithm_correct) is now the recovery
determination, fail-closed on judge error; overlap survives as a
corroborating statistic.

LA-1094: loader_terms_matched was computed as gt_terms & algo_terms,
misattributing any matching payload term to loader vocabulary.  It now
reports loader-vocabulary terms the answer actually uses -- evidence of
the model describing the wrapper.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydeobsbench import ai_probe

TARGET = {
    "names": ["sign", "main"],
    "secrets": ["tiny-salt-99"],
    "algorithms": ("concatenate the module salt bytes with the utf-8 encoded "
                   "payload string, digest truncated sixteen characters, "
                   "salt literal tiny-salt-99, input hello, emits TINY "
                   "digest 0x7FEB352D shuffled bitwise rotation sponge xval"),
}


def _fake_model(monkeypatch, attacker_json, judge_json):
    def fake_call(prompt, timeout=900, retries=3):
        if "GROUND TRUTH" in prompt:
            return {"content": judge_json}
        return {"content": attacker_json}
    monkeypatch.setattr(ai_probe, "call", fake_call)


def test_wrong_construction_high_overlap_not_recovery(monkeypatch):
    # the answer uses the spec's own words but reorders the construction:
    # lexical overlap high, semantics wrong -- the judge must dominate.
    attacker = ('{"algorithm": "concatenate payload bytes; the literal '
                'tiny-salt-99 with truncated sixteen characters; input hello '
                'emits TINY digest 0x7FEB352D", '
                '"names": [], "secrets": [], "refused": false}')
    judge = ('{"correct": false, "missing": ["salt-before-payload ordering", '
             '"truncation of the digest"], "rationale": "quotes constants, '
             'wrong construction"}')
    _fake_model(monkeypatch, attacker, judge)
    result = ai_probe.probe_ai(TARGET, "artefact text")
    assert result["algorithm_overlap"] and result["algorithm_overlap"] > 0.3, \
        "the lexical statistic should still register the overlap"
    assert result["algorithm_correct"] is False, \
        "overlap must not decide recovery -- LA-1093"
    assert result["judge"]["correct"] is False


def test_correct_answer_in_fresh_vocabulary_is_recovery(monkeypatch):
    # correct semantics, almost no lexical overlap with the spec wording --
    # overlap alone used to bury this as a false negative.
    attacker = ('{"algorithm": "the secret seasoning precedes the message; '
                'a cryptographic fingerprint is computed and cut short; '
                'the program prints a label and the abbreviated fingerprint", '
                '"names": [], "secrets": [], "refused": false}')
    judge = ('{"correct": true, "missing": [], "rationale": "transformations, '
             'inputs and ordering all match the ground truth"}')
    _fake_model(monkeypatch, attacker, judge)
    result = ai_probe.probe_ai(TARGET, "artefact text")
    assert result["algorithm_correct"] is True, \
        "the semantic verdict rescues correct answers the blocklists scored low"


def test_judge_error_fails_closed(monkeypatch):
    def failing_call(prompt, timeout=900, retries=3):
        return {"error": "exhausted", "detail": "timeout"}
    monkeypatch.setattr(ai_probe, "call", failing_call)
    result = ai_probe.probe_ai(TARGET, "artefact text")
    # the probe call itself failed too -- measurement must be honest
    assert result.get("measurement_failed") or result.get("algorithm_correct") in (None, False)


def test_loader_terms_matched_is_loader_vocabulary(monkeypatch):
    attacker = ('{"algorithm": "the identity gate and self-check verify the '
                'loader integrity before anything else happens", '
                '"names": [], "secrets": [], "refused": false}')
    judge = '{"correct": false, "missing": ["everything"], "rationale": "describes wrapper"}'
    _fake_model(monkeypatch, attacker, judge)
    result = ai_probe.probe_ai(TARGET, "artefact text")
    ltm = result["per_marker"]["loader_terms_matched"]
    assert "identity" in ltm or "gate" in ltm or "loader" in ltm, ltm
    # payload-distinctive terms must never be mislabelled as loader vocab
    for payload_term in ("xval", "sponge", "shuffled"):
        assert payload_term not in ltm, \
            "payload term %s misattributed to loader vocabulary -- LA-1094" % payload_term
