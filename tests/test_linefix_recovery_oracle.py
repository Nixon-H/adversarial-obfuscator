"""LA-1089/LA-1090: recovery oracle is semantic, budget is a hard wall-clock.

LA-1089: keyword overlap decided recovery -- quoting two distinctive markers
while misunderstanding the algorithm scored correct.  Markers are now only
the measurability pre-filter; correctness additionally requires a semantic
judge verdict comparing the answer against the ground truth's
transformations/inputs/outputs/ordering, failing closed on judge error.

LA-1090: budget_s was a per-attempt timeout, so 3 retries plus backoff
sleeps stretched a 900 s budget past 2700 s.  The deadline now spans the
whole call: retries and backoff are charged against it, and answers
arriving past the budget count as not-recovered.
"""
import os
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydeobsbench import ai_probe, timing_probe

# ---------- LA-1089: verdict composition ----------


def test_keyword_overlap_alone_is_not_recovery():
    prefilter = {"measurable": True, "correct": True}
    judge_reject = {"judged": True, "correct": False}
    final = timing_probe.compose_verdict(prefilter, judge_reject)
    assert not final["correct"], \
        "quoting markers while misunderstanding must not count as recovery"


def test_judge_error_fails_closed():
    prefilter = {"measurable": True, "correct": True}
    judge_down = {"judged": False, "correct": False, "error": "exhausted"}
    final = timing_probe.compose_verdict(prefilter, judge_down)
    assert not final["correct"]
    assert final["fail_closed"], \
        "a judge that could not run must be reported, not silently passed"


def test_full_affirmation_required():
    prefilter = {"measurable": True, "correct": True}
    judge_ok = {"judged": True, "correct": True}
    assert timing_probe.compose_verdict(prefilter, judge_ok)["correct"]


def test_judge_prompt_carries_ground_truth_and_candidate(monkeypatch):
    captured = {}

    def fake_call(prompt, timeout=300, retries=1):
        captured["prompt"] = prompt
        return {"content": '{"correct": false, "missing": ["ordering"], '
                           '"rationale": "quotes constants only"}'}

    monkeypatch.setattr(ai_probe, "call", fake_call)
    target = {"algorithms": "transform step one then step two 0xDEADBEEF"}
    verdict = timing_probe.judge_answer(target, "it uses 0xDEADBEEF somehow")
    assert not verdict["correct"] and verdict["judged"]
    assert "step one then step two" in captured["prompt"]
    assert "0xDEADBEEF somehow" in captured["prompt"]


def test_live_path_never_passes_on_markers_alone(monkeypatch):
    """End-to-end with a mocked model: marker-quoting answer, judge rejects."""
    calls = {"n": 0}

    def fake_call(prompt, timeout=900, retries=3):
        calls["n"] += 1
        if "GROUND TRUTH" in prompt:
            # judge round: the answer quotes markers but misunderstands
            return {"content": '{"correct": false, "missing": ["transformations"], '
                               '"rationale": "no relationships stated"}'}
        # attacker round: answer rich in distinctive markers, no understanding
        return {"content": '{"algorithm": "0x7FEB352D tiny-salt-99 sixteen hello TINY", '
                           '"names": [], "secrets": [], "refused": false}'}

    monkeypatch.setattr(ai_probe, "call", fake_call)
    target = {"algorithms": ("salt literal tiny-salt-99 truncated sixteen "
                             "characters input hello emits TINY digest 0x7FEB352D "
                             "shuffled bitwise rotation sponge")}
    result = timing_probe.time_to_recovery(target, "artefact text", budget_s=60)
    assert calls["n"] == 2, "the judge round must actually run"
    assert result["time_to_recovery_s"] is None, \
        "marker overlap without semantic correctness is not recovery"
    assert result["verdict"]["correct"], \
        "pre-filter evidence is still reported for what it is"
    assert not result["final"]["correct"]


# ---------- LA-1090: hard wall-clock budget ----------


def _sleeper_cli(tmp_path, sleep_s):
    cli = tmp_path / "fake-opencode"
    cli.write_text("#!/bin/sh\nsleep %d\n" % sleep_s, encoding="utf-8")
    cli.chmod(cli.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(cli)


def test_call_deadline_spans_retries(monkeypatch, tmp_path):
    monkeypatch.setattr(ai_probe, "OPENCODE", _sleeper_cli(tmp_path, 30))
    started = time.monotonic()
    out = ai_probe.call("prompt", timeout=3, retries=3)
    elapsed = time.monotonic() - started
    assert out.get("error"), "a sleeper past the deadline cannot succeed"
    # pre-fix this shape took 3*3 + 5 + 15 = ~29 s; the deadline caps it near 3 s
    assert elapsed < 8, "retries and backoff escaped the wall-clock budget"


def test_over_budget_answer_is_not_recovery(monkeypatch):
    def slow_call(prompt, timeout=900, retries=3):
        if "GROUND TRUTH" in prompt:
            return {"content": '{"correct": true, "missing": [], "rationale": "ok"}'}
        # simulate the attacker call returning but past the tiny budget
        time.sleep(1.2)
        return {"content": '{"algorithm": "tiny-salt-99 sixteen hello TINY 0x7FEB352D xval", '
                           '"names": [], "secrets": [], "refused": false}'}

    monkeypatch.setattr(ai_probe, "call", slow_call)
    target = {"algorithms": ("salt literal tiny-salt-99 truncated sixteen "
                             "characters input hello emits TINY digest 0x7FEB352D "
                             "shuffled bitwise rotation sponge")}
    result = timing_probe.time_to_recovery(target, "artefact", budget_s=1)
    assert result["over_budget"]
    assert result["time_to_recovery_s"] is None, \
        "an answer past the attacker-cost budget is not recovered within it"
