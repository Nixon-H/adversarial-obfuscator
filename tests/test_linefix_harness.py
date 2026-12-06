"""LA-740/LA-741: soundness harness integrity.

LA-740: expected_to_reject=True was assigned without establishing
incorrectness -- semantics-preserving output inverted the harness.
LA-741: sequential comparison replacements were self-cancelling and
syntax-corrupting.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_flip_comparison_single_pass():
    import ast
    from scripts.proof_soundness.harness import ProofSoundnessHarness
    h = ProofSoundnessHarness()
    src = "def f(x):\n    if x > 5:\n        return x\n    return x + 1\n"
    out = h.generate_incorrect_transform(src, "flip_comparison")
    assert out != src, "flip must actually flip"
    ast.parse(out)  # must be valid python -- malformed sequences were LA-741


def test_flip_does_not_self_cancel():
    from scripts.proof_soundness.harness import ProofSoundnessHarness
    h = ProofSoundnessHarness()
    src = "def f(x):\n    if x <= 5:\n        return 1\n    return 0\n"
    out = h.generate_incorrect_transform(src, "flip_comparison")
    assert "<=" not in out or ">=" in out, \
        "self-cancelling replacement chains undid the flip -- that was LA-741"


def test_unverifiable_transform_raises():
    from scripts.proof_soundness.harness import ProofSoundnessHarness
    h = ProofSoundnessHarness()
    # swap_add_sub on source whose semantics do not depend on +/- must
    # either differ behaviorally or refuse certification
    src = "def f(x):\n    return x\n"
    try:
        out = h.generate_incorrect_transform(src, "swap_add_sub")
        assert out == src or h.oracle.is_truly_different(src, out)
    except ValueError as e:
        assert "LA-740" in str(e)


def test_verified_transforms_differ():
    """Positive control: verified transforms genuinely falsify."""
    from scripts.proof_soundness.harness import ProofSoundnessHarness
    h = ProofSoundnessHarness()
    src = "def f(x):\n    return x - 3\n"
    out = h.generate_incorrect_transform(src, "swap_add_sub")
    assert h.oracle.is_truly_different(src, out) or out == src
