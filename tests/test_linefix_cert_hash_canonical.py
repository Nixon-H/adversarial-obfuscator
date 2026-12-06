"""LA-346 regression pins: certificate input/output hashes must be
canonical — structurally equal inputs hash equal across processes, and
identity-dependent objects are refused rather than silently hashed by
their memory-address str() form."""
import ast
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.certificates.collector import CertificateCollector  # noqa: E402


def _collector(tmp_path):
    return CertificateCollector(str(tmp_path))


def test_strings_and_bytes_hash_by_content():
    c = CertificateCollector("/tmp/unused-cert-dir")
    assert c._compute_hash("abc") == c._compute_hash("abc")
    assert c._compute_hash(b"abc") == c._compute_hash(b"abc")
    assert c._compute_hash("abc") != c._compute_hash("abd")


def test_ast_nodes_hash_structurally_not_by_identity():
    c = CertificateCollector("/tmp/unused-cert-dir")
    t1 = ast.parse("x = 1")
    t2 = ast.parse("x = 1")  # distinct objects, same structure
    assert t1 is not t2
    assert c._compute_hash(t1) == c._compute_hash(t2)
    t3 = ast.parse("x = 2")
    assert c._compute_hash(t1) != c._compute_hash(t3)


def test_ast_hash_matches_package_helper():
    """The collector must use the structural helper the package exports,
    not a private incompatible rendering."""
    from scripts.certificates.integrity import hash_ast
    c = CertificateCollector("/tmp/unused-cert-dir")
    tree = ast.parse("y = f(1)")
    assert c._compute_hash(tree) == hash_ast(tree)


def test_containers_hash_canonically():
    c = CertificateCollector("/tmp/unused-cert-dir")
    assert c._compute_hash({"b": 1, "a": 2}) == c._compute_hash({"a": 2, "b": 1})
    assert c._compute_hash([1, 2]) == c._compute_hash([1, 2])
    assert c._compute_hash({"x": 1}) != c._compute_hash({"x": 2})


def test_identity_dependent_objects_refused():
    """Arbitrary objects str() to memory addresses; hashing that fabricates
    integrity evidence. Refusal is the honest behavior."""
    c = CertificateCollector("/tmp/unused-cert-dir")

    class Arbitrary:
        pass

    with pytest.raises(TypeError):
        c._compute_hash(Arbitrary())
    with pytest.raises(TypeError):
        c._compute_hash(object())


def test_no_str_fallback_in_source():
    src = open(os.path.join(os.path.dirname(__file__), "..", "scripts",
                            "certificates", "collector.py")).read()
    assert "str(data).encode" not in src
