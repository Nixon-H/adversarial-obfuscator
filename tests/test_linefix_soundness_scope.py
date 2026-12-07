"""LA-742 regression pins: honest soundness-harness scope."""
import sys

sys.path.insert(0, ".")
from scripts.proof_soundness.harness import ProofSoundnessHarness


def test_la742_out_of_scope_not_failed():
    h = ProofSoundnessHarness()
    rep = h.run_all(["fragment_safety"])
    assert rep.failed == 0, "out-of-scope must not count as failure"
    assert rep.out_of_scope_count > 0


def test_la742_jit_lines_not_fragments():
    src = open("scripts/proof_soundness/harness.py").read()
    assert 'fragments = test.original_source.split' not in src


def test_la742_scope_note_present():
    h = ProofSoundnessHarness()
    rep = h.run_all(["fragment_safety", "watermark_survivability"])
    assert "out of scope" in rep.scope_note


def test_la742_score_excludes_out_of_scope():
    h = ProofSoundnessHarness()
    rep = h.run_all(["fragment_safety"])
    assert rep.total == rep.passed + rep.failed
    # no in-scope tests -> no fabricated unsoundness
    assert rep.failed == 0
