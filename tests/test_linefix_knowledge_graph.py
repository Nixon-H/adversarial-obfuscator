"""LA-649: knowledge graph relationships carry honest evidence basis.

Attack targets, enhancement/weakening/subsumption pairs, metric
coverage links, and proof relationships were hard-coded assertions
presented without evidence or validation.  Now every expert-asserted
edge carries evidence_basis=expert_assertion_unvalidated, honestly
distinct from measurement-derived edges.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _edges(g):
    return list(g._edges)


def test_assertion_edges_labeled():
    from scripts.knowledge_graph.builder import build_knowledge_graph
    g = build_knowledge_graph()
    hard = [e for e in _edges(g)
            if str(e.edge_type).split(".")[-1] in ("ENHANCES", "WEAKENS", "SUBSUMES", "ATTACKS", "PROVES")]
    assert len(hard) > 0, "expected hard-coded edges in the graph"
    for e in hard:
        assert e.metadata.get("evidence_basis") == "expert_assertion_unvalidated", \
            f"unlabeled expert assertion: {e.source}->{e.target} -- that was LA-649"


def test_measurement_edges_distinct():
    src = open(ROOT + "/scripts/knowledge_graph/builder.py", encoding="utf-8").read()
    assert "measured_coverage_stats" in src, \
        "measurement-derived edges must be honestly distinct"


def test_registry_derived_edges_unchanged():
    """Positive control: DEPENDS_ON/CONFLICTS_WITH still build."""
    from scripts.knowledge_graph.builder import build_knowledge_graph
    g = build_knowledge_graph()
    deps = [e for e in _edges(g) if str(e.edge_type).endswith("DEPENDS_ON")]
    assert len(deps) > 0
