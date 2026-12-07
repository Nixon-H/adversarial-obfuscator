"""LA-653 regression pins: knowledge-graph merge ownership and conflict honesty.

Pre-fix merge() inserted the other graph's mutable node objects directly and
let existing-node metadata win silently.  These tests pin both directions:
legitimate complementary graph data still merges, while aliasing and ambiguous
metadata precedence are gone.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.knowledge_graph import (  # noqa: E402
    EdgeType,
    GraphEdge,
    GraphNode,
    KnowledgeGraph,
    NodeType,
)


def _node(node_id="feature", **kwargs):
    return GraphNode(id=node_id, node_type=NodeType.FEATURE, **kwargs)


def test_merge_deep_copies_imported_nodes_and_edges():
    """Negative control for the LA-653 aliasing defect.

    Mutating the source objects after merge must not mutate the merged graph,
    and mutating the merged graph must not write back into the source graph.
    """
    source = KnowledgeGraph()
    source_node = _node("src", metadata={"items": ["original"]})
    sink_node = _node("sink")
    edge = GraphEdge(
        source="src",
        target="sink",
        edge_type=EdgeType.ENHANCES,
        metadata={"evidence": ["measured"]},
    )
    source.add_node(source_node)
    source.add_node(sink_node)
    source.add_edge(edge)

    merged = KnowledgeGraph()
    merged.merge(source)

    source_node.metadata["items"].append("source-node-mutation")
    edge.metadata["evidence"].append("source-edge-mutation")
    assert merged.get_node("src").metadata["items"] == ["original"]
    assert merged._edges[0].metadata["evidence"] == ["measured"]

    merged.get_node("src").metadata["items"].append("merged-node-mutation")
    merged._edges[0].metadata["evidence"].append("merged-edge-mutation")
    assert source_node.metadata["items"] == ["original", "source-node-mutation"]
    assert edge.metadata["evidence"] == ["measured", "source-edge-mutation"]


def test_merge_recursively_unions_complementary_metadata_and_properties():
    """Positive control: independent evidence from duplicate nodes is kept."""
    left = KnowledgeGraph()
    right = KnowledgeGraph()
    left.add_node(_node(
        "feature",
        metadata={"depends_on": ["base"], "nested": {"left": 1}},
        properties={"category": {"left_only": True}},
    ))
    right.add_node(_node(
        "feature",
        metadata={"conflicts_with": ["bad"], "nested": {"right": 2}},
        properties={"category": {"right_only": True}, "strength": 0.7},
    ))

    left.merge(right)
    node = left.get_node("feature")
    assert node.metadata == {
        "depends_on": ["base"],
        "nested": {"left": 1, "right": 2},
        "conflicts_with": ["bad"],
    }
    assert node.properties == {
        "category": {"left_only": True, "right_only": True},
        "strength": 0.7,
    }


def test_conflicting_metadata_fails_closed_and_merge_is_atomic():
    """The old positional winner is gone: ambiguous truth is rejected.

    The untyped metadata schema cannot tell which scalar is newer or better
    evidence, so merge must not invent one.  A second valid node in the same
    input must not appear after the failed merge either.
    """
    target = KnowledgeGraph()
    target.add_node(_node("feature", metadata={"score": 1}))
    incoming = KnowledgeGraph()
    incoming.add_node(_node("feature", metadata={"score": 2}))
    incoming.add_node(_node("valid-new-node"))

    before = target.to_dict()
    with pytest.raises(ValueError, match="no recency/evidence ordering"):
        target.merge(incoming)

    assert target.to_dict() == before
    assert target.get_node("valid-new-node") is None


def test_conflicting_node_type_and_description_are_not_silently_overwritten():
    target = KnowledgeGraph()
    target.add_node(_node("feature", description="measured implementation"))

    wrong_type = KnowledgeGraph()
    wrong_type.add_node(GraphNode(id="feature", node_type=NodeType.METRIC))
    with pytest.raises(ValueError, match="type feature != metric"):
        target.merge(wrong_type)

    wrong_description = KnowledgeGraph()
    wrong_description.add_node(_node("feature", description="unvalidated assertion"))
    with pytest.raises(ValueError, match="differing descriptions"):
        target.merge(wrong_description)

    assert target.get_node("feature").description == "measured implementation"


def test_legitimate_topology_merge_and_exact_duplicate_edge_remain_intact():
    """Positive control for ordinary graph composition after the strict fix."""
    left = KnowledgeGraph()
    left.add_node(_node("a"))
    right = KnowledgeGraph()
    right.add_node(_node("a"))
    right.add_node(_node("b"))
    right.add_edge(GraphEdge("a", "b", EdgeType.DEPENDS_ON, weight=0.8))

    left.merge(right)
    assert left.size() == (2, 1)
    assert [n.id for n in left.get_neighbors("a")] == ["b"]
    assert left._edges[0].weight == 0.8

    # Exact duplicates remain idempotent; a different payload for the same
    # relationship is ambiguous and must still fail closed (LA-652 interaction).
    left.merge(right)
    assert left.size() == (2, 1)
    conflicting = KnowledgeGraph()
    conflicting.add_node(_node("a"))
    conflicting.add_node(_node("b"))
    conflicting.add_edge(GraphEdge("a", "b", EdgeType.DEPENDS_ON, weight=0.9))
    with pytest.raises(ValueError, match="conflicting duplicate edge"):
        left.merge(conflicting)
    assert left.size() == (2, 1)
