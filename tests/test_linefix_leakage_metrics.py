"""LA-656/657/658 regression pins: leakage measurement honesty.

LA-656: semantic similarity was name-keyed rather than structural.
  Positive control: renamed-but-identical structure must measure as
  preserved.  Negative control: genuinely different structure must not.
  Collision trap: two non-isomorphic same-degree-sequence digraphs must
  be distinguished from the isomorphic case -- degree sequences are
  necessary-but-not-sufficient for isomorphism, so a degree-sequence
  proxy cannot make this distinction; the exact VF2 implementation can.
LA-657: CFG builder operand extraction and scope honesty.
LA-658: no categorical effectiveness certification from uncalibrated
  heuristics; fully-inconclusive reports must not claim low leakage.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.leakage.metrics import (
    compute_cfg_similarity,
    compute_cfg_similarity_detailed,
    compute_call_graph_similarity,
    digraphs_isomorphic,
)
from scripts.leakage.scorer import _generate_recommendations


# ---------------- LA-656: structural, not name-keyed ----------------

def test_la656_renamed_isomorphic_cfg_measures_high():
    """Positive control: structurally identical but fully renamed code
    must score as structurally preserved."""
    cfg_a = {"f::b1": ["f::b2"], "f::b2": []}
    cfg_b = {"g::x1": ["g::x2"], "g::x2": []}
    score, evidence = compute_cfg_similarity_detailed(cfg_a, cfg_b)
    assert score == 100.0, "renamed-but-identical structure is exactly isomorphic"
    assert evidence["basis"] == "isomorphic_exact"


def test_la656_different_shape_measures_low():
    """Negative control: genuinely different structure must NOT measure
    as preserved."""
    cfg_a = {"f::b1": ["f::b2"], "f::b2": []}
    cfg_c = {"g::x1": [], "g::x2": [], "g::x3": []}
    assert compute_cfg_similarity(cfg_a, cfg_c) < 50.0


def test_la656_degree_sequence_collision_trap_distinguished():
    """THE TRAP: a directed 6-cycle and two disjoint directed 3-cycles
    have IDENTICAL sorted in/out degree sequences (every node is 1-in/1-out
    in both) yet are non-isomorphic.  A degree-sequence proxy scores them
    as identical shape; exact isomorphism must distinguish them."""
    cyc6 = {f"n{i}": [f"n{(i + 1) % 6}"] for i in range(6)}
    tri2 = {"a0": ["a1"], "a1": ["a2"], "a2": ["a0"],
            "b0": ["b1"], "b1": ["b2"], "b2": ["b0"]}
    # sanity: same node count, same degree multiset -- the collision is real
    assert digraphs_isomorphic(cyc6, tri2) is False
    iso_score = compute_cfg_similarity(cyc6, dict(cyc6))
    trap_score = compute_cfg_similarity(cyc6, tri2)
    assert iso_score == 100.0
    assert trap_score < 100.0, "non-isomorphic pair must never reach the exact-isomorphism score"
    assert iso_score - trap_score >= 10.0, \
        "collision pair must be clearly distinguished, not marginally separated"


def test_la656_scrambled_order_isomorphism_still_exact():
    """VF2 path: isomorphic graphs whose insertion order is scrambled so
    the positional fast path cannot prove it must still measure 100."""
    # 6-cycle relabelled with a non-order-preserving permutation
    cyc6 = {f"n{i}": [f"n{(i + 1) % 6}"] for i in range(6)}
    # insertion order x2,x4,x0,x1,x3,x5 mapping n0->x2 n1->x4 n2->x0 n3->x1 n4->x3 n5->x5
    mapping = {"n0": "x2", "n1": "x4", "n2": "x0", "n3": "x1", "n4": "x3", "n5": "x5"}
    scrambled = {}
    for k in ["n2", "n4", "n0", "n3", "n5", "n1"]:  # deliberately scrambled insertion
        scrambled[mapping[k]] = [mapping[t] for t in cyc6[k]]
    score, evidence = compute_cfg_similarity_detailed(cyc6, scrambled)
    assert score == 100.0
    assert evidence["basis"] == "isomorphic_exact"


def test_la656_recycled_names_cannot_fabricate_similarity():
    """The inverse failure of the pre-fix: structurally DIFFERENT graphs
    that recycle the same names must not appear similar."""
    cfg_a = {"entry": ["bb1"], "bb1": ["bb2"], "bb2": []}
    cfg_b = {"entry": [], "bb1": [], "bb2": []}  # same names, zero edges
    assert compute_cfg_similarity(cfg_a, cfg_b) < 100.0


def test_la656_identical_cfg_exact():
    cfg_a = {"entry": ["bb1"], "bb1": ["bb2"], "bb2": []}
    assert compute_cfg_similarity(cfg_a, dict(cfg_a)) == 100.0


def test_la656_empty_cfgs():
    assert compute_cfg_similarity({}, {}) == 100.0


def test_la656_evidence_labels_basis():
    """Evidence labels must state what is actually proven."""
    cfg_a = {"f::b1": ["f::b2"], "f::b2": []}
    cfg_c = {"g::x1": [], "g::x2": [], "g::x3": []}
    _, evidence = compute_cfg_similarity_detailed(cfg_a, cfg_c)
    assert evidence["basis"] in ("structural_graded_not_isomorphic",
                                 "structural_graded_unverified")
    assert evidence["graded_cap"] < 100.0


def test_la656_call_graph_renamed_isomorphic_measures_high():
    calls_a = {"main": ["add", "sub"], "add": ["mul"], "sub": [], "mul": []}
    calls_b = {"f0": ["f1", "f2"], "f1": ["f3"], "f2": [], "f3": []}
    assert compute_call_graph_similarity(calls_a, calls_b) == 100.0


def test_la656_call_graph_structurally_different_low():
    calls_a = {"main": ["add", "sub"], "add": [], "sub": []}
    calls_b = {"run": ["mul"], "mul": []}
    assert compute_call_graph_similarity(calls_a, calls_b) < 50.0


def test_la656_vf2_correctness_pin():
    """Known non-isomorphic same-size same-degree-multiset pairs must
    return exactly False (proven), never True."""
    # two triangles pointing opposite directions in one component set
    g1 = {"a": ["b"], "b": ["c"], "c": ["a"], "d": ["e"], "e": ["f"], "f": ["d"]}
    g2 = {"a": ["b"], "b": ["c"], "c": ["a"], "d": ["e"], "e": ["f"], "f": ["e"]}
    assert digraphs_isomorphic(g1, g2) is False


# ---------------- LA-657: CFG builder operand honesty ----------------

def test_la657_operand_objects_resolved_to_labels():
    from scripts.leakage.analyzers import IntentLeakageAnalyzer

    class Op:
        def __init__(self, label):
            self.label = label

    class Term:
        def __init__(self, opcode, operands):
            self.opcode = opcode
            self.operands = operands

    class Block:
        def __init__(self, label, term):
            self.label = label
            self.terminator = term

    class Func:
        def __init__(self, name, blocks):
            self.name = name
            self.blocks = blocks

    class Mod:
        def __init__(self, funcs):
            self.functions = funcs

    an = IntentLeakageAnalyzer()
    m = Mod([Func("f", [Block("entry", Term("jmp", [Op("next")])), Block("next", None)])])
    cfg = an._build_cfg(m)
    assert cfg.get("f::entry") == ["f::next"], "operand objects must resolve to labels"
    assert not any("object at 0x" in str(v) for v in cfg.values()), "no bogus object-repr labels"


def test_la657_real_ir_cfg_edges_are_valid_labels():
    """Integration control on the real compiler: every CFG edge target
    must be a real block key, never a bogus interpolated repr."""
    from irgen.compile import compile_py_to_ir
    from scripts.leakage.analyzers import IntentLeakageAnalyzer

    src = (
        "def f(x):\n"
        "    if x > 0:\n"
        "        y = x + 1\n"
        "    else:\n"
        "        y = x - 1\n"
        "    while y < 100:\n"
        "        y = y * 2\n"
        "    return y\n"
    )
    module = compile_py_to_ir(src)
    cfg = IntentLeakageAnalyzer()._build_cfg(module)
    keys = set(cfg.keys())
    assert len(keys) >= 4, "the sample compiles to a nontrivial CFG"
    dangling = [t for succs in cfg.values() for t in succs if t not in keys]
    assert not dangling, f"edges target nonexistent blocks: {dangling}"
    # the if/while structure must produce at least one conditional (2-successor) block
    assert any(len(succs) == 2 for succs in cfg.values())


def test_la657_recompiled_structure_isomorphic_under_renaming():
    """End-to-end LA-656+657: a real compiled CFG, consistently renamed,
    is exactly isomorphic to itself."""
    from irgen.compile import compile_py_to_ir
    from scripts.leakage.analyzers import IntentLeakageAnalyzer

    src = (
        "def f(x):\n"
        "    if x > 0:\n"
        "        y = x + 1\n"
        "    else:\n"
        "        y = x - 1\n"
        "    return y\n"
    )
    module = compile_py_to_ir(src)
    cfg = IntentLeakageAnalyzer()._build_cfg(module)
    renamed = {}
    mapping = {k: k.replace("f::", "zz9::") for k in cfg}
    for k, succs in cfg.items():
        renamed[mapping[k]] = [mapping.get(t, t) for t in succs]
    assert compute_cfg_similarity(cfg, renamed) == 100.0


def test_la657_scope_comment_present():
    src = open(ROOT + "/scripts/leakage/analyzers.py", encoding="utf-8").read()
    assert "LA-657" in src
    assert "ret/jmp/br/unreachable" in src


# ---------------- LA-658: no categorical certification ----------------

def test_la658_no_categorical_certification():
    recs = _generate_recommendations(10.0, 10.0, 10.0, 10.0)
    assert not any("is effective" in r for r in recs), "no categorical assurance"
    assert any("not certification" in r for r in recs), "honest calibration note required"


def test_la658_weights_honestly_labeled_uncalibrated():
    src = open(ROOT + "/scripts/leakage/scorer.py", encoding="utf-8").read()
    assert "uncalibrated" in src.lower() or "no validation evidence" in src.lower()


def test_la658_fully_inconclusive_report_never_claims_low_leakage():
    """When no channel measured anything, the report must not contain
    the 'low measured leakage' line -- nothing measured low, nothing
    measured at all."""
    from scripts.leakage.scorer import compute_sli

    class BrokenIR:
        pass  # no .functions attribute: every analyzer inconclusive

    report = compute_sli(BrokenIR(), BrokenIR())
    assert report.inconclusive is True
    assert any("INCONCLUSIVE" in r for r in report.recommendations)
    assert not any(r.startswith("Low measured leakage") for r in report.recommendations), \
        "a fully inconclusive report claiming low measured leakage is a false statement"
    assert not any("is effective" in r for r in report.recommendations)


def test_la658_partially_inconclusive_notes_exclusion():
    """Count-mismatched IR makes the variable channel inconclusive while
    the other channels still measure -- the exclusion note must name it."""
    from scripts.leakage.scorer import compute_sli
    from irgen.compile import compile_py_to_ir

    one_fn = compile_py_to_ir("def f(x):\n    return x + 1\n")
    # no shared function names AND unequal counts: the variable channel
    # cannot establish any correspondence and is honestly inconclusive
    three_fn = compile_py_to_ir(
        "def g(x):\n    return x + 1\n"
        "def h(y):\n    return y * 2\n"
        "def i(z):\n    return z - 3\n"
    )
    report = compute_sli(one_fn, three_fn)
    assert report.inconclusive is False
    assert any("inconclusive components excluded" in r for r in report.recommendations)
