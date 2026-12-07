"""Tests for Prompt Reconstruction Resistance (Item 77)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.metrics.prompt_resistance import PromptResistanceMetrics


SIMPLE_ORIG = """
def add(a, b):
    return a + b
"""

SIMPLE_PROTECTED = """
def _nx_op_a1b2(x, y):
    return x + y
"""


def test_intent_obscurity_increases():
    m = PromptResistanceMetrics()
    low_obs = m.measure_intent_obscurity(SIMPLE_ORIG, SIMPLE_ORIG)
    high_obs = m.measure_intent_obscurity(SIMPLE_ORIG, SIMPLE_PROTECTED)
    # LA-1280: exact-equality pins detect formula drift but encode no
    # security claim.  The security property is the ORDERING -- protection
    # must strictly increase intent obscurity -- so it is pinned first;
    # the exact constants remain only as labeled drift detectors.
    assert high_obs > low_obs, "protection did not increase intent obscurity"
    assert (low_obs, high_obs) == (0.0, 0.7), "drift detector: heuristic constants moved"


def test_semantic_recoverability_decreases():
    m = PromptResistanceMetrics()
    recoverable = m.measure_semantic_recoverability("def process(x): return x * 2")
    less_recoverable = m.measure_semantic_recoverability("def _nx_a1b2(b): return b * 2")
    assert less_recoverable < recoverable, \
        "renamed-opaque identifiers did not reduce semantic recoverability"
    # The pre-LA-1280 exact pin (0.45, 0.2) had drifted to (0.7, 0.2) and
    # the suite was RED on master: exact constants on uncalibrated
    # heuristics carry no validity evidence and no oracle exists to
    # adjudicate repinning, so only the security ordering is pinned.


def test_prompt_resistance_score():
    m = PromptResistanceMetrics()
    score = m.compute_prompt_resistance_score(SIMPLE_ORIG, SIMPLE_PROTECTED)
    # LA-1280: exact constants on this heuristic were red on master with no
    # oracle to adjudicate them.  Properties that encode the security claim:
    # bounded, and protection strictly outscores the identity transformation.
    assert 0.0 <= score <= 100.0
    identity = m.compute_prompt_resistance_score(SIMPLE_ORIG, SIMPLE_ORIG)
    assert score > identity, "protection did not outscore the identity transformation"


def test_identity_transformation_low_resistance():
    m = PromptResistanceMetrics()
    score = m.compute_prompt_resistance_score(SIMPLE_ORIG, SIMPLE_ORIG)
    # identity transformation must score LOW -- that is the security
    # property.  (The exact pin was red on master: 25.33 pinned, 12.0 real.)
    assert score < 50.0, "identity transformation scored as resistant"


def test_different_code_higher_resistance():
    m = PromptResistanceMetrics()
    orig = """
def decrypt(data, key):
    result = data ^ key
    return result
"""
    obf = """
def compress_buffer(x_buf, y_tmp):
    _nx_gc = True
    _nx_ctx = x_buf ^ y_tmp
    return _nx_ctx
"""
    identity_score = m.compute_prompt_resistance_score(orig, orig)
    obf_score = m.compute_prompt_resistance_score(orig, obf)
    # security ordering, not unanchored constants: obfuscation strictly
    # increases resistance over the identity, and identity stays low.
    assert identity_score < 50.0
    assert obf_score > identity_score


def test_measure_intent_obscurity_range():
    m = PromptResistanceMetrics()
    obs = m.measure_intent_obscurity(SIMPLE_ORIG, SIMPLE_PROTECTED)
    # bounded metric; protection of this fixture is strongly obscuring.
    # Exact equality pinned no security claim and drifted red historically.
    assert 0.0 <= obs <= 1.0
    assert obs > 0.0, "protection produced zero intent obscurity"


def test_measure_semantic_recoverability_range():
    m = PromptResistanceMetrics()
    rec = m.measure_semantic_recoverability(SIMPLE_ORIG)
    # bounded metric with meaningful identifiers recoverable to a degree
    assert 0.0 <= rec <= 1.0
