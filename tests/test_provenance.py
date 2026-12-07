"""Tests for provenance poisoning techniques."""
import ast
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.provenance.poisoner import ProvenancePoisoner
from scripts.provenance.metrics import ProvenanceMetrics


SIMPLE_SCRIPT = """
def greet(name):
    msg = "hello " + name
    return msg

def add(a, b):
    return a + b

print(greet("world"))
"""


def _parse(src: str) -> ast.Module:
    return ast.parse(src)


def _execute(code: str, ns: dict | None = None) -> None:
    if ns is None:
        ns = {}
    exec(code, ns)


def test_fake_call_graph_creates_functions():
    tree = _parse(SIMPLE_SCRIPT)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ["fake_call_graphs"]})
    code = ast.unparse(tree)
    assert "_nx_decoy_validate_license" in code
    assert "_nx_decoy_check_integrity" in code
    assert "_nx_decoy_verify_signature" in code
    assert "_nx_decoy_report_status" in code
    _execute(code)


def _decoy_call_edges(tree):
    """AST-structural caller->callee edges among decoy functions, covering
    both direct calls and the globals()['name'] indirection the generator
    uses."""
    edges = {}
    for fn in [n for n in ast.walk(tree)
               if isinstance(n, ast.FunctionDef) and n.name.startswith("_nx_decoy_")]:
        callees = set()
        for node in ast.walk(fn):
            if isinstance(node, ast.Call):
                f = node.func
                if isinstance(f, ast.Name) and f.id.startswith("_nx_decoy_"):
                    callees.add(f.id)
                if isinstance(f, ast.Subscript):
                    sl = f.slice
                    if (isinstance(sl, ast.Constant) and isinstance(sl.value, str)
                            and sl.value.startswith("_nx_decoy_")):
                        callees.add(sl.value)
        edges[fn.name] = callees
    return edges


def _has_cycle(edges):
    color = {}

    def visit(n):
        color[n] = 1
        for m in edges.get(n, ()):
            if m not in color or color.get(m) == 0:
                if m in edges and visit(m):
                    return True
            elif color.get(m) == 1:
                return True
        color[n] = 2
        return False

    for n in edges:
        if n not in color:
            color[n] = 0
    return any(visit(n) for n in list(edges) if color.get(n) in (None, 0))


def test_fake_call_graph_circular_dependency():
    """LA-1451: circularity must be proven structurally -- the pre-fix
    fallback assertion was satisfied by any output merely CONTAINING a
    decoy name, so isolated non-circular decoys passed."""
    tree = _parse(SIMPLE_SCRIPT)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ["fake_call_graphs"]})
    code = ast.unparse(tree)
    assert "_nx_decoy_verify_signature" in code
    edges = _decoy_call_edges(tree)
    assert len(edges) >= 3, "too few decoys for a meaningful graph"
    assert any(edges.values()), "no decoy calls another decoy at all"
    assert _has_cycle(edges), (
        "the fake call graph has no circular dependency -- the deception "
        "narrative is a tree, not a cycle")
    _execute(code)


def test_fake_apis_generated():
    tree = _parse(SIMPLE_SCRIPT)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ["fake_apis"]})
    code = ast.unparse(tree)
    assert "_nx_fake_api_verify" in code
    assert "_nx_fake_http_request" in code
    assert "_nx_fake_api_decrypt" in code
    assert "_nx_fake_api_attest" in code
    assert "Authorization" in code
    # This asserts the generator emitted the decoy host into SOURCE TEXT; it is
    # not URL sanitization. The anchored form also keeps CodeQL's URL-substring
    # rule from reading a generation test as a security control.
    assert re.search(r"https://api\.verify\.com(?:/|$)", code)
    _execute(code)


def test_fake_protocol_parsers_generated():
    tree = _parse(SIMPLE_SCRIPT)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ["fake_protocol_parsers"]})
    code = ast.unparse(tree)
    assert "_nx_proto_parse" in code
    assert "_nx_proto_crc16" in code
    assert "_nx_proto_handshake" in code
    assert "_nx_proto_decapsulate" in code
    assert "Checksum mismatch" in code
    assert "struct" in code
    _execute(code)


def test_believable_dead_paths_generated():
    tree = _parse(SIMPLE_SCRIPT)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ["believable_dead_paths"]})
    code = ast.unparse(tree)
    assert "_NX_POISON_SALT_" in code
    assert "_nx_check_" in code
    assert "hashlib" in code
    _execute(code)


def test_misleading_imports_generated():
    tree = _parse(SIMPLE_SCRIPT)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ["misleading_imports"]})
    code = ast.unparse(tree)
    misleading_keywords = ["cryptography", "socket", "ssl", "requests"]
    found = any(kw in code for kw in misleading_keywords)
    assert found, "Expected at least one misleading import, got none"
    _execute(code)


def test_all_techniques_compose():
    tree = _parse(SIMPLE_SCRIPT)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ProvenancePoisoner.CATEGORIES})
    code = ast.unparse(tree)
    assert "_nx_decoy_validate_license" in code
    assert "_nx_fake_api_verify" in code
    assert "_nx_proto_parse" in code
    assert "_NX_POISON_SALT_" in code
    assert "cryptography" in code
    _execute(code)


def test_poisoned_code_executes_correctly():
    src = """
def add(a, b):
    return a + b

result = add(2, 3)
"""
    tree = _parse(src)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ProvenancePoisoner.CATEGORIES})
    code = ast.unparse(tree)
    namespace = {}
    _execute(code, namespace)
    assert namespace["result"] == 5


def test_metrics_fake_call_graph_complexity():
    tree = _parse(SIMPLE_SCRIPT)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ["fake_call_graphs"]})
    metrics = ProvenanceMetrics()
    result = metrics.measure_confusion(tree)
    assert result["fake_call_graph_complexity"] >= 1
    assert result["fake_call_graph_edges"] >= 1


def test_metrics_fake_api_count():
    tree = _parse(SIMPLE_SCRIPT)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ["fake_apis"]})
    metrics = ProvenanceMetrics()
    result = metrics.measure_confusion(tree)
    assert result["fake_api_count"] >= 3


def test_metrics_protocol_parser_count():
    tree = _parse(SIMPLE_SCRIPT)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ["fake_protocol_parsers"]})
    metrics = ProvenanceMetrics()
    result = metrics.measure_confusion(tree)
    assert result["protocol_parser_count"] >= 3


def test_metrics_decoy_function_pct():
    tree = _parse(SIMPLE_SCRIPT)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ProvenancePoisoner.CATEGORIES})
    metrics = ProvenanceMetrics()
    result = metrics.measure_confusion(tree)
    assert result["decoy_function_count"] >= 5
    assert result["decoy_function_pct"] > 0


def test_metrics_misleading_import_ratio():
    tree = _parse(SIMPLE_SCRIPT)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ["misleading_imports"]})
    metrics = ProvenanceMetrics()
    result = metrics.measure_confusion(tree)
    assert result["misleading_import_count"] >= 1
    assert result["total_import_count"] >= 2


def test_syntactic_validity_after_all_techniques():
    src = """
def process(data):
    return data.strip()

class Handler:
    def handle(self, req):
        return {"status": 200, "body": req}

async def fetch(url):
    return url
"""
    tree = _parse(src)
    poisoner = ProvenancePoisoner(seed=42)
    tree = poisoner.poison(tree, {"categories": ProvenancePoisoner.CATEGORIES})
    code = ast.unparse(tree)
    ast.parse(code)
    _execute(code)


def test_deterministic_with_seed():
    tree1 = _parse(SIMPLE_SCRIPT)
    tree2 = _parse(SIMPLE_SCRIPT)
    p1 = ProvenancePoisoner(seed=123)
    p2 = ProvenancePoisoner(seed=123)
    t1 = p1.poison(tree1, {"categories": ["fake_call_graphs", "fake_apis"]})
    t2 = p2.poison(tree2, {"categories": ["fake_call_graphs", "fake_apis"]})
    assert ast.unparse(t1) == ast.unparse(t2)


def test_poison_level_mapping():
    _parse(SIMPLE_SCRIPT)
    ProvenancePoisoner(seed=42)
    for level, expected in [(1, ["fake_call_graphs"]),
                            (2, ["fake_call_graphs", "fake_apis"]),
                            (3, ["fake_call_graphs", "fake_apis", "fake_protocol_parsers"])]:
        tree2 = _parse(SIMPLE_SCRIPT)
        p = ProvenancePoisoner(seed=42)
        # LA-1452: invoke the PRODUCTION level mapping instead of
        # rebuilding it by hand -- the hand-built copy let the documented
        # mapping be missing or wrong while this test passed.
        cats = ProvenancePoisoner.categories_for_level(level)
        result = p.poison(tree2, {"categories": cats})
        code = ast.unparse(result)
        if level >= 1:
            assert "_nx_decoy_validate_license" in code, f"Level {level} missing call graphs"
        if level >= 2:
            assert "_nx_fake_api_verify" in code, f"Level {level} missing fake APIs"
        if level >= 3:
            assert "_nx_proto_parse" in code, f"Level {level} missing protocol parsers"
        _execute(code)


# ── Constant-mask reproducibility ─────────────────────────────────────
def test_constant_masking_is_reproducible_under_build_seed(monkeypatch):
    """Two seeded runs must mask identically.

    The mask used to come from `random.Random()` (OS entropy) while the
    docstring promised "from build_seed" — every seeded-build reproducibility
    guarantee was silently false for payloads reaching this transform.
    """
    from obfuscator.provenance import obfuscate_algorithmic_constants

    src = ast.parse("K1 = 0x9E3779B9\nK2 = 2654435761\n")
    monkeypatch.setenv("NX_BUILD_SEED", "12345")
    out_a = ast.unparse(obfuscate_algorithmic_constants(ast.parse(ast.unparse(src))))
    out_b = ast.unparse(obfuscate_algorithmic_constants(ast.parse(ast.unparse(src))))
    assert out_a == out_b, "same NX_BUILD_SEED must produce identical masking"

    monkeypatch.setenv("NX_BUILD_SEED", "12346")
    out_c = ast.unparse(obfuscate_algorithmic_constants(ast.parse(ast.unparse(src))))
    assert out_c != out_a, "a different seed must produce different masking"


def test_constant_masking_still_hides_the_constant(monkeypatch):
    """Masking must not leave the original constant in the output."""
    from obfuscator.provenance import obfuscate_algorithmic_constants

    monkeypatch.setenv("NX_BUILD_SEED", "999")
    tree = ast.parse("K1 = 0x9E3779B9\n")
    out = ast.unparse(obfuscate_algorithmic_constants(tree))
    assert "0x9E3779B9" not in out and "2654435761" not in out, (
        "the masked constant leaked into the output verbatim")
