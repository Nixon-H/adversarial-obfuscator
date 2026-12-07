"""LA-650/651/652 regression pins: registry/graph semantic honesty."""
import sys

import pytest

sys.path.insert(0, ".")
from scripts.knowledge_graph.feature_registry import ALL_FEATURES
from scripts.knowledge_graph.graph import EdgeType, GraphEdge, GraphNode, KnowledgeGraph, NodeType


def test_la650_every_feature_has_implementation_status():
    assert all("implementation_status" in f for f in ALL_FEATURES)
    valid = {"inert_metadata_only", "declared_active_unverified", "measured_active"}
    assert all(f["implementation_status"] in valid for f in ALL_FEATURES)


def test_la650_inert_features_honestly_marked():
    feats = {f["id"]: f for f in ALL_FEATURES}
    assert feats["temporal_keys"]["implementation_status"] == "inert_metadata_only", \
        "documented-inert feature must not read as active protection"


def test_la651_conflicts_symmetric():
    feats = {f["id"]: f for f in ALL_FEATURES}
    for f in ALL_FEATURES:
        for other in f.get("conflicts_with", []):
            if other in feats:
                assert f["id"] in feats[other].get("conflicts_with", []), \
                    f"conflict {f['id']}<->{other} must be symmetric"


def test_la652_dangling_edge_rejected():
    kg = KnowledgeGraph()
    kg.add_node(GraphNode(id="a", node_type=NodeType.FEATURE))
    with pytest.raises(ValueError):
        kg.add_edge(GraphEdge(source="a", target="ghost", edge_type=EdgeType.DEPENDS_ON))


def test_la652_conflicting_duplicate_rejected():
    kg = KnowledgeGraph()
    kg.add_node(GraphNode(id="a", node_type=NodeType.FEATURE))
    kg.add_node(GraphNode(id="b", node_type=NodeType.FEATURE))
    kg.add_edge(GraphEdge(source="a", target="b", edge_type=EdgeType.DEPENDS_ON, weight=1.0))
    kg.add_edge(GraphEdge(source="a", target="b", edge_type=EdgeType.DEPENDS_ON, weight=1.0))
    with pytest.raises(ValueError):
        kg.add_edge(GraphEdge(source="a", target="b", edge_type=EdgeType.DEPENDS_ON, weight=2.0))


def test_la652_unknown_types_rejected():
    kg = KnowledgeGraph()
    with pytest.raises(ValueError):
        kg.from_dict({"nodes": [{"id": "x", "node_type": "bogus"}], "edges": []})
    kg2 = KnowledgeGraph()
    kg2.add_node(GraphNode(id="x", node_type=NodeType.FEATURE))
    with pytest.raises(ValueError):
        kg2.from_dict({"nodes": [{"id": "x", "node_type": "feature"}],
                       "edges": [{"source": "x", "target": "x", "edge_type": "bogus"}]})
