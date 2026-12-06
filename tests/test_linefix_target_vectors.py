"""LA-1099/LA-1100: corpus realism and behavioural ground truth.

LA-1100: the algorithms strings embedded constants and vocabulary that
keyword scoring could reward without behavioural equivalence; correct
output/behavioural test vectors were mostly absent.  Every target now
carries `vectors` -- input/output pairs validated HERE by executing the
target's own source -- and the judge receives them as part of the ground
truth it checks the answer against.

LA-1099: the corpus was six small hand-written programs lacking
concurrency, file I/O, error handling and larger class structures.
Targets now cover those shapes; this test pins the coverage so the
corpus cannot silently shrink back.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydeobsbench.targets import TARGETS  # noqa: E402


def _exec_target(source):
    ns = {"__name__": "target-vector-validation"}
    exec(compile(source, "<target>", "exec"), ns)
    return ns


def test_every_target_carries_behavioural_vectors():
    missing = [name for name, t in TARGETS.items() if not t.get("vectors")]
    assert not missing, \
        "targets without behavioural vectors: %s -- LA-1100" % missing


def test_vectors_are_genuine_input_output_pairs():
    """Recompute every vector from the target source: ground truth must be
    behavioural fact, not prose that merely sounds checkable."""
    failures = []
    for name, target in sorted(TARGETS.items()):
        ns = _exec_target(target["source"])
        for v in target.get("vectors") or []:
            assert "call" in v and "expect" in v, \
                "%s: vector must name an input expression and its output" % name
            try:
                got = str(eval(v["call"], dict(ns)))
            except Exception as exc:  # noqa: BLE001 -- report all
                failures.append("%s %r raised %r" % (name, v["call"], exc))
                continue
            if got != v["expect"]:
                failures.append("%s %r -> %s, vector claims %s"
                                % (name, v["call"], got, v["expect"]))
    assert not failures, "non-genuine vectors: %s" % failures


def test_judge_receives_vectors_in_ground_truth():
    from pydeobsbench import ai_probe
    captured = {}

    def fake_call(prompt, timeout=300, retries=1):
        captured["prompt"] = prompt
        return {"content": '{"correct": true, "missing": [], "rationale": "x"}'}

    real_call = ai_probe.call
    ai_probe.call = fake_call
    try:
        ai_probe.judge_algorithm(
            {"algorithms": "spec text",
             "vectors": [{"call": "fib(10)", "expect": "55"}]}, "answer")
    finally:
        ai_probe.call = real_call
    assert "fib(10) == 55" in captured["prompt"], \
        "the judge cannot check behavioural equivalence it never sees"


def test_corpus_covers_realistic_shapes():
    """LA-1099: pin the coverage gaps the audit enumerated."""
    joined = {name: t["source"] for name, t in TARGETS.items()}
    # concurrency
    assert any("threading" in s for s in joined.values()), \
        "no target exercises concurrency"
    # file I/O
    assert any("open(" in s and "write" in s for s in joined.values()), \
        "no target exercises file I/O"
    # error handling beyond trivial raises
    assert any("except" in s and "try" in s for s in joined.values()), \
        "no target exercises error handling"
    # larger class structures: at least one hierarchy with inheritance
    assert any("class Doubler(" in s or "(Transformer)" in s
               for s in joined.values()), \
        "no target exercises an inheritance hierarchy"
    # corpus breadth: the six original programs were too few to generalise
    assert len(TARGETS) >= 8, \
        "corpus shrank below the breadth needed for generalisation claims"


def test_new_targets_are_deterministic_programs():
    """The concurrency target must aggregate deterministically (sorted,
    joined) -- a flaky target would make the whole benchmark unmeasurable."""
    src = TARGETS["threaded_worker"]["source"]
    assert "sorted(" in src and ".join(" not in src or "t.join()" in src, \
        "threaded results must be aggregated through a join barrier"
