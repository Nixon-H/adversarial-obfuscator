"""LA-042 regression pins: variants must preserve the original callable name
as a public alias — external call sites must never break."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

SRC = """
def compute(x):
    return x * 2 + 1

def caller():
    return compute(5)
"""


def _variant():
    from irgen.variant_pool import generate_variants
    return generate_variants(SRC, "compute", num_variants=1, seed=b'\x01' * 32)[0]


def test_public_alias_present():
    v = _variant()
    assert "\ncompute =" in v


def test_external_api_executes():
    """End-to-end: the variant must answer to the original name with
    identical semantics."""
    ns = {}
    exec(_variant(), ns)
    assert ns["compute"](5) == 11
    assert ns["compute"](0) == 1


def test_internal_consistency_preserved():
    ns = {}
    exec(_variant(), ns)
    assert ns["caller"]() == 11


def test_alias_is_renamed_implementation():
    """The alias must point at the renamed variant, not a duplicate copy."""
    ns = {}
    exec(_variant(), ns)
    renamed = [n for n in ns if n.startswith("compute_") and callable(ns[n])]
    assert renamed, "no renamed implementation found"
    assert ns["compute"] is ns[renamed[0]]
