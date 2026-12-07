"""LA-828/829/830 regression pins: ROP runtime contract honesty."""
import sys

sys.path.insert(0, ".")


def test_la828_termination_unmodeled_declared():
    src = open("scripts/rop/rop_compiler.py").read()
    assert "chain_exhausted_unmodeled" in src
    assert "termination_note" in src


def test_la829_encoding_not_confidentiality():
    src = open("scripts/rop/rop_compiler.py").read()
    assert "reversible ENCODING" in src or "reversible encoding" in src
    assert "zero confidentiality" in src.lower() or "provides none" in src


def test_la830_deployability_declared():
    src = open("scripts/rop/rop_compiler.py").read()
    assert "DEPLOYABILITY NOTICE" in src
    assert "not evidence of" in src or "NOT evidence" in src


def test_la829_key_colocation_warned():
    src = open("scripts/rop/rop_compiler.py").read()
    assert "CONFIDENTIALITY NOTICE" in src
