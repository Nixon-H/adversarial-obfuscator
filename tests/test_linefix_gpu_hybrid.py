"""LA-284 regression pins: gpu-hybrid evidence must state it is a
machinery demonstration, not payload protection."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage28_gpu_hybrid.py")


def test_doc_states_demo_scope():
    src = open(STAGE).read()
    assert "machinery demonstration" in src


def test_manifest_marks_not_integrated():
    src = open(STAGE).read()
    assert '"integrated": False' in src
    assert "machinery_demo_not_payload_protection" in src
