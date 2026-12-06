"""LA-300 regression pins: kernel-assist evidence must state that no
protection is wired into the artifact."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage_kernel_assist.py")


def test_doc_no_false_wiring_claim():
    src = open(STAGE).read()
    assert "wires MemoryGuard configuration for" not in src
    assert "nothing is wired" in src


def test_manifest_marks_not_integrated():
    src = open(STAGE).read()
    assert "'integrated': False" in src
