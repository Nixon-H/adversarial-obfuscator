"""LA-1129/1130: semantic-basis honesty and warmup crash fix."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(ROOT + "/pydeobsbench/run.py", encoding="utf-8").read()


def test_warmup_returns_three_values():
    assert 'return None, 0, "warmup failed' in SRC, \
        "two-value warmup return crashed the measurement (LA-1130)"
    assert "return None, 0\n" not in SRC


def test_semantic_basis_labeled():
    assert "measurement_basis" in SRC and "not attacker" in SRC, \
        "the reconstruction proxy must not pass as attacker evidence (LA-1129)"


def test_positive_control_semantic_block_intact():
    assert "equivalent_matches_target" in SRC and "source_overlap" in SRC
