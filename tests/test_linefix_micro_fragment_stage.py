"""LA-285: micro-fragmentation discarded fragments and key while reporting enabled.

The stage fragmented the payload inside a local executor, wrote metadata
with a withheld key, and exited with nothing consumable.  Fixed to the
validated-evidence pattern: the fragments must decrypt back to the exact
input in-build, the evidence file admits it is validation evidence, and
the caller fails the build when the opted-in stage fails.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_roundtrip_validation_present_and_correct():
    from scripts.fragment.micro_fragment import (
        MicroFragmentExecutor, _derive_sequence_key, _xor_encrypt)
    code = "print('x')\ny = 2\n" * 40
    ex = MicroFragmentExecutor(master_key=os.urandom(32), fragment_size=64)
    ex.fragment_code(code)
    recon = b""
    for frag in ex.fragments:
        key = _derive_sequence_key(ex.master_key, frag.index)
        recon += _xor_encrypt(frag.encrypted, key)
    assert recon == code.encode("utf-8"), "fragment reconstruction mismatch"


def test_stage_validates_and_labels_evidence():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage30_micro_fragment.py"), encoding="utf-8").read()
    assert "Round-trip validation: PASS" in src
    assert "reconstructed != code.encode" in src
    assert '"<destroyed>"' in src
    assert "roundtrip_validated" in src


def test_caller_cannot_swallow_stage_failure():
    src = open(os.path.join(ROOT, "scripts", "build.py"), encoding="utf-8").read()
    i = src.index("stage_micro_fragment(_code, opts)")
    region = src[i:i + 500]
    assert "raise RuntimeError" in region, (
        "the caller must not log-and-continue when an explicitly-enabled "
        "research stage fails")
    assert "log(\"ERROR\", f\"Micro-fragment execution failed" not in region or \
        "raise" in region
