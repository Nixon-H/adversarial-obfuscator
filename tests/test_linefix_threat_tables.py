"""LA-308 regression pins: threat tables must use the build-specific
knowledge graph passed to generate_all, not always the static default."""
import os
import sys
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

BUILDER = os.path.join(os.path.dirname(__file__), "..", "scripts",
                       "artifacts", "builder.py")


def test_param_wired():
    src = open(BUILDER).read()
    assert "knowledge_graph=knowledge_graph," in src
    assert "knowledge_graph: dict = None," in src


def test_build_specific_derivation():
    src = open(BUILDER).read()
    assert "knowledge_graph.get(\"attack_vectors\")" in src or \
        'knowledge_graph["attack_vectors"]' in src or \
        "knowledge_graph.get('attack_vectors')" in src or \
        ".get("attack_vectors")" in src


def test_fallback_preserved():
    src = open(BUILDER).read()
    assert "knowledge_graph_data().get(" in src


def test_behavioral_build_specific_table():
    from scripts.artifacts.builder import ArtifactBuilder
    with tempfile.TemporaryDirectory() as td:
        b = ArtifactBuilder(td, td)
        kg = {
            'attack_vectors': [{'name': 'PIN_VECTOR_ZZZ', 'severity': 'high'}],
            'targets': [{'name': 'Control Flow'}],
            'mitigations': [{'name': 'CFG Flattening'}],
            'attack_target_map': {'0': [0]},
            'mitigation_map': {'0': [0]},
        }
        b._generate_tables({}, {}, td, knowledge_graph=kg)
        tp = os.path.join(td, 'threat_model.md')
        content = open(tp).read()
        assert 'PIN_VECTOR_ZZZ' in content
        assert 'CFG Flattening' in content
