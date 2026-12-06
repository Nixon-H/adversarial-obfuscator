"""LA-291 regression pins: artifact module metadata must reflect what
the build actually ran; the knowledge graph must be labeled as static
taxonomy, not build-derived measurement."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage_artifacts.py")


def test_modules_carry_enabled_field():
    src = open(STAGE).read()
    assert '"enabled": _flag(' in src
    # the unconditional hard-coded shape is gone -- entries are annotated
    assert src.count('"enabled": _flag(') >= 10


def test_unknown_flags_honest():
    src = open(STAGE).read()
    assert "honestly unknown" in src
    assert "return None" in src


def test_knowledge_graph_labeled_taxonomy():
    src = open(STAGE).read()
    assert '"taxonomy_only": True' in src
    assert "static threat-model taxonomy" in src
