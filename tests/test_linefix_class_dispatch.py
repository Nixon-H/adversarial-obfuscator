"""LA-301 regression pins: class-dispatch evidence must state it is a
machinery demonstration, not payload protection."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage_class_dispatch.py")


def test_doc_states_demo_scope():
    src = open(STAGE).read()
    assert "machinery demonstration" in src  # docstring wraps the phrase


def test_config_marks_not_integrated():
    src = open(STAGE).read()
    assert '"integrated": False' in src
    assert "machinery_demo_not_payload_protection" in src
