"""
metrics.py

Purpose:
Low-level similarity and entropy metrics used by the semantic leakage
analyzers. Each function computes a single numeric score comparing
two IR modules (original vs. obfuscated).

Architectural Role:
Computational primitives for the leakage module. These are pure
functions with no side effects, designed to be composed by the
higher-level analyzers in analyzers.py.

Execution Context:
Called by analyzers (VariableLeakageAnalyzer, IntentLeakageAnalyzer,
ArchitectureLeakageAnalyzer) during leakage computation. Each function
takes IR module data and returns a numeric score.

Dependencies:
- Standard library (math, collections.Counter, typing)

Security Relevance:
Each metric captures a different obfuscation quality dimension:
- CFG similarity: how well control-flow obfuscation hides the CFG
- Opcode histogram: how much instruction selection changes
- Entropy: instruction diversity after obfuscation
- Name preservation: identifier renaming effectiveness
- Call graph similarity: call-graph restructuring effectiveness

Maintenance Notes:
- LA-656: compute_cfg_similarity and compute_call_graph_similarity are
  STRUCTURAL comparisons, not name-keyed joins.  Graph shape is
  compared independent of node labels: exact digraph isomorphism
  (insertion-order fast path, then bounded VF2 backtracking) decides
  full structural preservation (score 100.0); non-isomorphic pairs
  receive a graded divergence score from isomorphism-invariant
  features (jointly-compressed WL refinement color/edge-type multiset
  overlap, weak-component size overlap, size agreement), always capped
  strictly below 100.0 so the graded heuristic can never masquerade as
  proven structural equivalence.  The pre-fix compared exact node
  names, so successful renaming made fully preserved structure
  invisible (similarity 0.0) while recycled names could fabricate
  similarity -- measurement inverted exactly when protection worked.
- The graded divergence score is a HEURISTIC: it never decides
  equivalence, and its evidence labels state the comparison basis.
  VF2 is exact but exponential in the worst case, so it is bounded by
  a node cap and a step budget; instances beyond the budget are scored
  by the graded path with an "unverified" basis label rather than
  hanging the build pipeline.
- compute_name_preservation filters out purely numeric SSA names
  (%0, %1, etc.) which are automatically assigned and not meaningful.
- All functions return 0-100 scores where higher = more similar
  (more leakage). The caller inverts or thresholds as needed.
"""

from __future__ import annotations
import math
from collections import Counter
from typing import Any

# Bounded exact-search limits.  CFGs/call graphs in this pipeline are
# small (tens of nodes); the caps exist so a pathological input cannot
# hang the build -- beyond them the score degrades to the graded
# heuristic with an honest "unverified" label rather than a hard failure.
_VF2_NODE_CAP = 64
_VF2_STEP_BUDGET = 50_000
_WL_MAX_ROUNDS = 32
# Graded structural divergence can never reach the exact-isomorphism
# score: 100.0 is reserved for verified structural preservation.
_GRADED_CAP = 99.0


# ---------------------------------------------------------------------
# Structural digraph comparison machinery (LA-656)
# ---------------------------------------------------------------------

def _normalize_digraph(graph: dict) -> tuple[int, list[set[int]], list[set[int]]]:
    """Normalize a {node: [successors]} digraph to index-based adjacency.

    Returns (n, out_adj, in_adj).  Edges targeting nodes absent from the
    key set are materialised as implicit sink nodes in first-appearance
    order so dangling references neither vanish nor crash comparison;
    both sides of a comparison receive the same treatment.  Duplicate
    edges collapse; self-loops are preserved.
    """
    nodes = list(graph.keys())
    idx = {node: i for i, node in enumerate(nodes)}
    extras: list = []
    for node, succs in graph.items():
        for tgt in succs or []:
            if tgt not in idx:
                idx[tgt] = len(nodes) + len(extras)
                extras.append(tgt)
    nodes.extend(extras)
    n = len(nodes)
    out_adj: list[set[int]] = [set() for _ in range(n)]
    in_adj: list[set[int]] = [set() for _ in range(n)]
    for node, succs in graph.items():
        u = idx[node]
        for tgt in succs or []:
            v = idx[tgt]
            if v not in out_adj[u]:
                out_adj[u].add(v)
                in_adj[v].add(u)
    return n, out_adj, in_adj


def _vf2_search(n: int, out1: list[set[int]], in1: list[set[int]],
                out2: list[set[int]], in2: list[set[int]],
                step_budget: int):
    """Exact digraph isomorphism via VF2-style backtracking.

    Verifies a bijection that preserves every edge in both directions.
    Returns True (isomorphic), False (proven non-isomorphic), or None
    when the step budget is exhausted before the search concludes.
    """
    mapping = [-1] * n  # g1 node -> g2 node
    inverse = [-1] * n  # g2 node -> g1 node
    cand: list[list[int]] = []
    for u in range(n):
        row = [v for v in range(n)
               if len(out2[v]) == len(out1[u]) and len(in2[v]) == len(in1[u])]
        if not row:
            return False  # degree signature unmatched: no bijection possible
        cand.append(row)
    # most-constrained-first ordering prunes the hardest branching early
    order = sorted(range(n), key=lambda u: (len(cand[u]), -(len(out1[u]) + len(in1[u]))))
    steps = 0

    def consistent(u: int, v: int) -> bool:
        # self-loop presence must match exactly
        if (u in out1[u]) != (v in out2[v]):
            return False
        # edges between u and already-mapped nodes must have image edges
        for w in out1[u]:
            mw = mapping[w]
            if mw != -1 and mw not in out2[v]:
                return False
        for w in in1[u]:
            mw = mapping[w]
            if mw != -1 and mw not in in2[v]:
                return False
        # and conversely: edges between v and already-used images must
        # have preimage edges -- without this direction the mapping can
        # invent structure the original never had
        for x in out2[v]:
            px = inverse[x]
            if px != -1 and px not in out1[u]:
                return False
        for x in in2[v]:
            px = inverse[x]
            if px != -1 and px not in in1[u]:
                return False
        return True

    def backtrack(depth: int):
        nonlocal steps
        if depth == n:
            return True
        u = order[depth]
        for v in cand[u]:
            if inverse[v] != -1:
                continue
            steps += 1
            if steps > step_budget:
                return None
            if consistent(u, v):
                mapping[u] = v
                inverse[v] = u
                result = backtrack(depth + 1)
                if result is not False:
                    return result  # True propagates success; None aborts on budget
                mapping[u] = -1
                inverse[v] = -1
        return False

    return backtrack(0)


def digraphs_isomorphic(graph_a: dict, graph_b: dict, *,
                        vf2_node_cap: int = _VF2_NODE_CAP,
                        step_budget: int = _VF2_STEP_BUDGET):
    """Exact digraph isomorphism, tri-state.

    Returns True/False when the exact answer is known, or None when the
    instance is too large or too hard for the bounded exact search (the
    honest "unknown" -- callers must not treat it as either verdict).

    The insertion-order fast path covers the common case in this
    pipeline: renaming transforms reorder neither blocks nor functions,
    so index-aligned adjacency equality is an O(E) exact proof.
    """
    n1, out1, in1 = _normalize_digraph(graph_a)
    n2, out2, in2 = _normalize_digraph(graph_b)
    if n1 != n2:
        return False
    e1 = sum(len(s) for s in out1)
    e2 = sum(len(s) for s in out2)
    if e1 != e2:
        return False
    if n1 == 0:
        return True
    if all(out1[i] == out2[i] for i in range(n1)):
        return True
    # cheap necessary condition before the exponential search
    sig1 = sorted((len(out1[i]), len(in1[i])) for i in range(n1))
    sig2 = sorted((len(out2[i]), len(in2[i])) for i in range(n2))
    if sig1 != sig2:
        return False
    if n1 > vf2_node_cap:
        return None
    return _vf2_search(n1, out1, in1, out2, in2, step_budget)


def _joint_wl_refinement(n1: int, out1: list[set[int]], in1: list[set[int]],
                         n2: int, out2: list[set[int]], in2: list[set[int]],
                         max_rounds: int = _WL_MAX_ROUNDS):
    """1-WL color refinement over the disjoint union of two digraphs.

    Refining both graphs in one index space makes color identities
    comparable across the pair (independent per-graph compression would
    assign unrelated ids).  Returns ((colors_a, colors_b),
    (edge_types_a, edge_types_b)) where colors are integer tuples and
    edge types count (color_u, color_v) pairs.  Isomorphic graphs always
    produce identical multisets; the converse does NOT hold, so these
    are divergence features, never an equivalence proof.
    """
    n = n1 + n2
    out_adj = [set(s) for s in out1] + [{j + n1 for j in s} for s in out2]
    in_adj = [set(s) for s in in1] + [{j + n1 for j in s} for s in in2]
    if n == 0:
        return ((), ()), (Counter(), Counter())

    def compress(colors: list) -> list[int]:
        table: dict = {}
        out = []
        for c in colors:
            cid = table.get(c)
            if cid is None:
                cid = len(table)
                table[c] = cid
            out.append(cid)
        return out

    colors = compress([(len(in_adj[i]), len(out_adj[i])) for i in range(n)])
    prev_signature = sorted(Counter(colors).values())
    for _ in range(max_rounds):
        refined = []
        for i in range(n):
            out_sig = tuple(sorted(colors[j] for j in out_adj[i]))
            in_sig = tuple(sorted(colors[j] for j in in_adj[i]))
            refined.append((colors[i], out_sig, in_sig))
        new_colors = compress(refined)
        signature = sorted(Counter(new_colors).values())
        colors = new_colors
        if signature == prev_signature:
            break  # partition stable: further rounds cannot refine it
        prev_signature = signature
    colors_a = tuple(colors[:n1])
    colors_b = tuple(colors[n1:])
    edge_types_a: Counter = Counter()
    for u in range(n1):
        for v in out_adj[u]:
            edge_types_a[(colors[u], colors[v])] += 1
    edge_types_b: Counter = Counter()
    for u in range(n1, n):
        for v in out_adj[u]:
            edge_types_b[(colors[u], colors[v])] += 1
    return (colors_a, colors_b), (edge_types_a, edge_types_b)


def _weak_component_sizes(n: int, out_adj: list[set[int]], in_adj: list[set[int]]) -> list[int]:
    """Sorted sizes of weakly connected components (edges treated as undirected)."""
    seen = [False] * n
    sizes: list[int] = []
    for start in range(n):
        if seen[start]:
            continue
        stack = [start]
        seen[start] = True
        size = 0
        while stack:
            u = stack.pop()
            size += 1
            for w in out_adj[u] | in_adj[u]:
                if not seen[w]:
                    seen[w] = True
                    stack.append(w)
        sizes.append(size)
    return sorted(sizes)


def _multiset_overlap(items_a, items_b) -> float:
    """Overlap ratio of two multisets in [0, 1]: intersection cardinality
    normalised by the larger multiset (0.0 when either side is empty,
    1.0 when both are)."""
    ca, cb = Counter(items_a), Counter(items_b)
    ta, tb = sum(ca.values()), sum(cb.values())
    if ta == 0 and tb == 0:
        return 1.0
    if ta == 0 or tb == 0:
        return 0.0
    overlap = sum((ca & cb).values())
    return overlap / max(ta, tb)


def _structural_divergence(n1, out1, in1, n2, out2, in2) -> tuple[float, dict]:
    """Graded structural similarity in [0, _GRADED_CAP] for digraph pairs
    whose exact isomorphism is negative or unknown.

    Combines isomorphism-invariant divergence features: jointly-compressed
    WL node-color overlap, WL edge-type overlap, weak-component size
    overlap, and node/edge count agreement.  This is a HEURISTIC divergence
    measure: two non-isomorphic graphs can share every one of these
    features, so the result is capped strictly below the exact-isomorphism
    score and is never evidence of structural equivalence.
    """
    (colors_a, colors_b), (et_a, et_b) = _joint_wl_refinement(n1, out1, in1, n2, out2, in2)
    node_overlap = _multiset_overlap(colors_a, colors_b)
    edge_overlap = _multiset_overlap(list(et_a.elements()), list(et_b.elements()))
    comp_overlap = _multiset_overlap(
        _weak_component_sizes(n1, out1, in1),
        _weak_component_sizes(n2, out2, in2),
    )
    e1 = sum(len(s) for s in out1)
    e2 = sum(len(s) for s in out2)
    node_agreement = min(n1, n2) / max(n1, n2, 1)
    if e1 == 0 and e2 == 0:
        edge_agreement = 1.0
    elif e1 == 0 or e2 == 0:
        edge_agreement = 0.0
    else:
        edge_agreement = min(e1, e2) / max(e1, e2)
    score01 = (0.40 * node_overlap + 0.25 * edge_overlap
               + 0.20 * comp_overlap + 0.15 * node_agreement * edge_agreement)
    evidence = {
        "wl_node_overlap": round(node_overlap, 4),
        "wl_edge_type_overlap": round(edge_overlap, 4),
        "component_overlap": round(comp_overlap, 4),
        "node_count_agreement": round(node_agreement, 4),
        "edge_count_agreement": round(edge_agreement, 4),
        "graded_cap": _GRADED_CAP,
    }
    return min(_GRADED_CAP, score01 * 100.0), evidence


def structural_digraph_similarity(graph_a: dict, graph_b: dict) -> tuple[float, dict]:
    """Name-independent structural similarity of two digraphs, 0-100.

    100.0 is reserved for EXACT verified isomorphism (insertion-order
    fast path or bounded VF2).  Everything else receives the graded
    divergence heuristic capped at _GRADED_CAP, with the comparison
    basis honestly recorded in the evidence dict:

    - isomorphic_exact: VF2-verified bijection (or insertion-order
      adjacency equality, itself an exact proof)
    - structural_graded_not_isomorphic: exact search proved the pair
      non-isomorphic; the score is heuristic divergence only
    - structural_graded_unverified: the instance exceeded the exact
      search budget; the score is heuristic divergence only
    - both_empty / one_empty: degenerate inputs
    """
    nodes_a = set(graph_a.keys())
    nodes_b = set(graph_b.keys())
    if not nodes_a and not nodes_b:
        return 100.0, {"basis": "both_empty"}
    n1, out1, in1 = _normalize_digraph(graph_a)
    n2, out2, in2 = _normalize_digraph(graph_b)
    if n1 == 0 or n2 == 0:
        return 0.0, {"basis": "one_empty", "graded_cap": _GRADED_CAP}
    iso = digraphs_isomorphic(graph_a, graph_b)
    if iso is True:
        return 100.0, {"basis": "isomorphic_exact"}
    score, evidence = _structural_divergence(n1, out1, in1, n2, out2, in2)
    evidence["basis"] = ("structural_graded_not_isomorphic" if iso is False
                         else "structural_graded_unverified")
    return score, evidence


def compute_cfg_similarity_detailed(cfg_a: dict[str, list[str]],
                                    cfg_b: dict[str, list[str]]) -> tuple[float, dict]:
    """CFG structural similarity with evidence: see structural_digraph_similarity.

    LA-656: this is deliberately name-independent.  A CFG encodes control
    flow SHAPE; whether that shape survives obfuscation is a property of
    the graph, not of the accidental identifiers labeling its nodes.
    """
    return structural_digraph_similarity(cfg_a, cfg_b)


def compute_cfg_similarity(cfg_a: dict[str, list[str]], cfg_b: dict[str, list[str]]) -> float:
    """
    Compute structural similarity between two CFGs as a 0-100 score.

    Higher values indicate more structural preservation (worse
    obfuscation).  100.0 means exact verified graph isomorphism; graded
    non-isomorphic divergence is capped strictly below that.  Node names
    play no role: renaming cannot hide preserved structure, and recycled
    names cannot fabricate it.
    """
    return compute_cfg_similarity_detailed(cfg_a, cfg_b)[0]


def compute_opcode_histogram(ir_module: Any) -> dict[str, float]:
    """
    Compute the normalized frequency histogram of opcodes in an IR module.

    Returns a dict of opcode -> proportion (0-1). Used by
    IntentLeakageAnalyzer to compare instruction selection patterns.
    """
    counter: Counter[str] = Counter()
    for func in ir_module.functions:
        for block in func.blocks:
            for inst in block.instructions:
                counter[inst.opcode] += 1
            if block.terminator:
                counter[block.terminator.opcode] += 1
    total = sum(counter.values())
    if total == 0:
        return {}
    return {op: count / total for op, count in counter.most_common()}


def compute_entropy(ir_module: Any) -> float:
    """
    Compute the Shannon entropy of opcode distribution in an IR module.

    Higher entropy means more diverse instruction selection, which is
    generally desirable for obfuscation (harder to predict patterns).
    """
    opcodes: list[str] = []
    for func in ir_module.functions:
        for block in func.blocks:
            for inst in block.instructions:
                opcodes.append(inst.opcode)
            if block.terminator:
                opcodes.append(block.terminator.opcode)
    if not opcodes:
        return 0.0
    freq: Counter[str] = Counter(opcodes)
    entropy = 0.0
    for count in freq.values():
        p = count / len(opcodes)
        entropy -= p * math.log2(p)
    return entropy


def compute_name_preservation(original: Any, obfuscated: Any) -> float:
    """
    Measure what percentage of meaningful names survive obfuscation.

    Filters out purely numeric SSA names (%0, %1, etc.) and compares
    function names and instruction result names. A lower score
    indicates better renaming.
    """
    orig_names: set[str] = set()
    for func in original.functions:
        orig_names.add(func.name)
        for block in func.blocks:
            for inst in block.instructions:
                if inst.result and inst.result.name and inst.result.name.startswith("%"):
                    orig_names.add(inst.result.name)
    obf_names: set[str] = set()
    for func in obfuscated.functions:
        obf_names.add(func.name)
        for block in func.blocks:
            for inst in block.instructions:
                if inst.result and inst.result.name and inst.result.name.startswith("%"):
                    obf_names.add(inst.result.name)
    if not orig_names:
        return 100.0
    common = orig_names & obf_names
    meaningful_common = {n for n in common if not n[1:].isdigit()}
    total_meaningful = {n for n in orig_names if not n[1:].isdigit()}
    if not total_meaningful:
        return 100.0
    return len(meaningful_common) / len(total_meaningful) * 100.0


def compute_call_graph_similarity_detailed(calls_a: dict[str, list[str]],
                                           calls_b: dict[str, list[str]]) -> tuple[float, dict]:
    """Call-graph structural similarity with evidence.

    LA-656: identical machinery to the CFG comparison.  Call topology is
    a graph shape; its preservation is name-independent.
    """
    return structural_digraph_similarity(calls_a, calls_b)


def compute_call_graph_similarity(calls_a: dict[str, list[str]], calls_b: dict[str, list[str]]) -> float:
    """
    Compute structural similarity between two call graphs as a 0-100 score.

    High similarity means the call-graph shape was preserved (weak
    obfuscation).  100.0 is exact verified isomorphism; the graded
    divergence path is capped below it and never proves equivalence.
    """
    return compute_call_graph_similarity_detailed(calls_a, calls_b)[0]
