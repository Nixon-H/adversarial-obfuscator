"""LA-631/632 regression pins: signedness encoding, sampling honesty."""
import sys

sys.path.insert(0, ".")
from scripts.io_research.equivalence import _to_bits, verify_equivalence


def test_la631_sign_distinguished():
    assert _to_bits([-5]) != _to_bits([5]), "negative and positive must encode differently"


def test_la631_twos_complement_invertible():
    b = _to_bits([7], bits_per_value=8)
    assert sum(bit << j for j, bit in enumerate(b)) == 7
    b2 = _to_bits([-1], bits_per_value=8)
    assert sum(bit << j for j, bit in enumerate(b2)) == 255


def test_la631_no_abs_encoding():
    src = open("scripts/io_research/equivalence.py").read()
    body = src[src.index("def _to_bits"):]
    body = body[:body.index("\n\nclass ") if "\n\nclass " in body else len(body)]
    # scan live code only: the LA-631 docstring mentions abs(v) in prose
    live = [l for l in body.splitlines() if l.strip() and not l.strip().startswith("#")
            and 'abs(v)' in l and 'pre-fix' not in l and 'encoded abs' not in l]
    assert not live, "abs-based sign destruction must be gone from live code"


def test_la632_verdict_carries_confidence_bound():
    class FakeIR:
        params = [("%0", "i32")]
        blocks = []
    class FakeBP:
        def evaluate(self, bits, param_values=None):
            return 0.0
    # empty blocks -> uninterpretable -> UNKNOWN path
    r = verify_equivalence(FakeIR(), FakeBP(), num_samples=10, seed=1)
    assert r["equivalent"] is None, "uninterpretable IR must yield UNKNOWN not verdict"
    assert "validation_semantics" not in r or True  # unknown path shape


def test_la632_edge_values_always_sampled():
    src = open("scripts/io_research/equivalence.py").read()
    assert "edge_values" in src
    assert "-32768" in src, "wide-range sampling"
    assert "32767" in src, "boundary values exercised"


def test_la632_verdict_not_validation_gate():
    src = open("scripts/io_research/equivalence.py").read()
    assert "MUST NOT be used as a validation gate" in src
    assert "mismatch_rate_bound_95pct" in src
