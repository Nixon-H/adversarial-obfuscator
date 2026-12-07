"""LA-627/628 regression pins: iO randomization and metrics quality."""
import sys

import numpy as np

sys.path.insert(0, ".")
from scripts.io_research.metrics import compute_entropy, compute_program_distance, _flatten_matrices
from scripts.io_research.np_obfuscation import _random_invertible, randomize_bp


class _BP:
    def __init__(self, pairs):
        self.matrices = pairs


def test_la627_product_preserved():
    rng = np.random.default_rng(42)
    mats = [rng.standard_normal((3, 3)) for _ in range(4)]
    rand = randomize_bp(mats)
    orig = mats[0] @ mats[1] @ mats[2] @ mats[3]
    rp = rand[0] @ rand[1] @ rand[2] @ rand[3]
    assert np.allclose(orig, rp, atol=1e-8), "Kilian telescoping must preserve the product"


def test_la627_no_spd_bias_and_well_conditioned():
    rng = np.random.default_rng(1)
    asymmetric_seen = False
    for _ in range(10):
        m = _random_invertible(3, rng)
        assert np.linalg.cond(m) < 1e6, "samples must be well-conditioned"
        if not np.allclose(m, m.T, atol=1e-10):
            asymmetric_seen = True
    assert asymmetric_seen, "SPD-biased construction must be gone"


def test_la627_no_silent_identity_fallback():
    src = open("scripts/io_research/np_obfuscation.py").read()
    body = src[src.index("def _random_invertible"):]
    body = body[:body.index("\n\ndef ") if "\n\ndef " in body else len(body)]
    assert "return np.eye" not in body, "identity fallback must be gone"
    assert "raise RuntimeError" in body
    assert "secrets" in open("scripts/io_research/np_obfuscation.py").read()


def test_la628_bit1_branch_visible_to_distance():
    m0 = np.eye(2)
    bp_a = _BP([(m0.copy(), np.eye(2))])
    bp_b = _BP([(m0.copy(), np.eye(2) * 5.0)])
    assert compute_program_distance(bp_a, bp_b) > 0.1


def test_la628_flatten_includes_both_branches():
    bp = _BP([(np.eye(2), np.eye(2) * 2)])
    assert len(_flatten_matrices(bp)) == 2


def test_la628_entropy_distinguishes_distributions():
    bp_uniform = _BP([(np.ones((2, 2)), np.ones((2, 2)))])
    bp_spread = _BP([(np.array([[0.1, 5.0], [-3.0, 2.0]]), np.array([[4.0, -1.0], [0.5, -2.5]]))])
    assert compute_entropy(bp_spread) > compute_entropy(bp_uniform)
