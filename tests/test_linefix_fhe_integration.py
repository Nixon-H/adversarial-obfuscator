"""LA-299 regression pins: FHE evidence must state the integration
boundary honestly — nothing is replaced or linked."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage_fhe_vm.py")


def test_doc_no_false_replacement_claim():
    src = open(STAGE).read()
    assert "replaces selected function bodies" not in src
    assert "nothing is replaced or integrated" in src


def test_manifest_marks_not_integrated():
    src = open(STAGE).read()
    assert "'integrated': False" in src
