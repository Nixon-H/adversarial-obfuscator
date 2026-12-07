"""LA-782 regression pins: provenance metrics honesty."""
import ast
import sys

sys.path.insert(0, ".")
from scripts.provenance.metrics import ProvenanceMetrics


def test_la782_legit_imports_not_misleading():
    m = ProvenanceMetrics()
    tree = ast.parse("import ssl\ndef f():\n    return ssl\n")
    r = m.measure_confusion(tree)
    assert r.get("misleading_import_count", 0) == 0


def test_la782_dead_guarded_counts():
    m = ProvenanceMetrics()
    tree = ast.parse("if 2 % 2 == 1:\n    try:\n        import ssl\n    except Exception:\n        pass\n")
    r = m.measure_confusion(tree)
    assert r.get("misleading_import_count", 0) == 1


def test_la782_honest_measurement_basis():
    m = ProvenanceMetrics()
    r = m.measure_confusion(ast.parse("x = 1\n"))
    assert r.get("measurement_basis", "").startswith("injected_marker_inventory")


def test_la782_live_crypto_not_evidence():
    m = ProvenanceMetrics()
    # live import of cryptography in real code is legitimate engineering
    tree = ast.parse("import cryptography\nfrom cryptography import x\n")
    r = m.measure_confusion(tree)
    assert r.get("misleading_import_count", 0) == 0
