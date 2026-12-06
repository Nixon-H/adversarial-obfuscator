"""LA-778: fake call-graph edges target defined functions.

Two of four decoy edges targeted names never defined
(_nx_decoy_check_ / _nx_decoy_report_ vs the defined
_check_integrity_ / _report_status_) -- every invocation failed
through the globals() lookup and the graph was uncallable noise.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _generated():
    import ast
    from scripts.provenance.poisoner import ProvenancePoisoner
    p = ProvenancePoisoner(seed=42)
    tree = ast.parse("pass\n")
    p._generate_fake_call_graphs(tree)
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)


def test_all_edges_resolve():
    import re
    code = _generated()
    ns = {}
    exec(code, ns)
    edges = re.findall(r"globals\(\)\['([^']+)'\]", code) or re.findall(r"globals\(\)\[.([^\x27\x22]+)[\x27\x22]\]", code)
    edges = re.findall(r"globals\(\)\[(?:'|\")([^'\"]+)(?:'|\")\]", code)
    assert len(edges) == 4, f"expected 4 decoy edges, got {len(edges)}"
    for target in edges:
        assert target in ns, \
            f"edge target {target} undefined -- uncallable graph was LA-778"


def test_genuine_cycle():
    import re
    code = _generated()
    edges = re.findall(r"globals\(\)\[['\"]([^'\"]+)['\"]\]", code)
    suffix = edges[0].rsplit("_", 1)[-1] if edges else ""
    expected = {
        f"_nx_decoy_validate_license_{suffix}",
        f"_nx_decoy_check_integrity_{suffix}",
        f"_nx_decoy_report_status_{suffix}",
        f"_nx_decoy_verify_signature_{suffix}",
    }
    assert set(edges) == expected, "the cycle must visit real definitions only"


def test_no_phantom_target_names():
    src = open(ROOT + "/scripts/provenance/poisoner.py", encoding="utf-8").read()
    seg = src[src.find("funcs_data = ["):src.find("funcs_data = [") + 900]
    assert 'f"_nx_decoy_check_{_sfx}"' not in seg, \
        "check_integrity is the defined name -- bare check_ never exists"
    assert 'f"_nx_decoy_report_{_sfx}"' not in seg


def test_decoys_construct():
    """Positive control: generation still produces 4 decoys."""
    code = _generated()
    ns = {}
    exec(code, ns)
    decoys = [n for n in ns if n.startswith("_nx_decoy_")]
    assert len(decoys) == 4
