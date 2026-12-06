"""LA-1023: the verifier is implementation-independent of the obfuscation
pipeline.

The verifier previously imported scripts.proofs.proof_carrying for
re-verification and scripts.certificates for chain parsing/validation --
the same producer-side modules whose output the verifier exists to check.
A compromised pipeline could therefore compromise the verifier's proof
logic, voiding the independence the package docstring promises.  The root
fix reimplements certificate parsing, hash-chain validation, and SMT
re-verification verifier-locally on stdlib+z3.
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# The verification-critical modules: no producer imports anywhere.
VERIFIER_FILES = (
    "scripts/verifier/standalone_verifier.py",
    "scripts/verifier/independent_chain.py",
    "scripts/verifier/independent_smt.py",
)

GOOD_PROOF = {
    "original_expr": "(bvadd x x)",
    "transformed_expr": "(bvmul x (_ bv2 8))",
    "input_names": ["x"],
    "input_size": 8,
}


def test_verifier_imports_no_producer_proof_logic():
    for rel in VERIFIER_FILES:
        tree = ast.parse(open(os.path.join(ROOT, rel), encoding="utf-8").read())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert "scripts.proofs" not in node.module, \
                    "%s still imports producer proof logic (%s) -- LA-1023" % (rel, node.module)
                assert "scripts.certificates" not in node.module, \
                    "%s still imports producer certificate logic (%s) -- LA-1023" % (rel, node.module)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert "scripts.proofs" not in alias.name
                    assert "scripts.certificates" not in alias.name


def test_extraction_path_has_no_producer_imports():
    """extract_proof_section (the verification-path entry in binary_reader)
    must carry no producer imports; any producer dependency is confined to
    the producer-side injection functionality."""
    tree = ast.parse(open(os.path.join(ROOT, "scripts/verifier/binary_reader.py"),
                          encoding="utf-8").read())

    def producer_imports_in(node):
        hits = []
        for sub in ast.walk(node):
            if isinstance(sub, ast.ImportFrom) and sub.module and (
                    "scripts.proofs" in sub.module or "scripts.certificates" in sub.module):
                hits.append(sub.module)
            elif isinstance(sub, ast.Import):
                hits.extend(a.name for a in sub.names
                            if "scripts.proofs" in a.name or "scripts.certificates" in a.name)
        return hits

    extract_fn = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "extract_proof_section":
            extract_fn = node
            break
    assert extract_fn is not None
    assert producer_imports_in(extract_fn) == [], \
        "the verification extraction path must not depend on producer logic"


def test_independent_smt_reverification_both_directions():
    from scripts.verifier.independent_smt import reverify_equivalence
    assert reverify_equivalence(GOOD_PROOF) is True, \
        "x+x == 2*x over 8-bit bitvectors must reverify as equivalent"
    bad = dict(GOOD_PROOF, transformed_expr="(bvmul x (_ bv3 8))")
    assert reverify_equivalence(bad) is False, "inequivalent expressions must fail closed"
    assert reverify_equivalence({"original_expr": "(bvadd x x)"}) is False, \
        "missing bindings must fail closed"
    # parse garbage must fail closed, not raise
    assert reverify_equivalence(dict(GOOD_PROOF, original_expr="(bvadd x")) is False


def test_endtoend_reverification_accepts_genuine_rejects_forged(tmp_path):
    from scripts.certificates.certificate import Certificate, CertificateChain
    from scripts.verifier.binary_reader import BinaryReader
    from scripts.verifier.standalone_verifier import StandaloneVerifier

    def build_art(name, proof_payload):
        cert = Certificate(
            pass_name="mba", input_hash="a" * 64, output_hash="a" * 64,
            equivalence_proof={"proof": proof_payload, "equivalent": True},
            duration_ms=1.0, timestamp="t", validated=True,
        )
        chain = CertificateChain(certificates=[cert])
        art = tmp_path / name
        art.write_bytes(b"print('hi')\n")
        BinaryReader().inject_proof_section(str(art), chain.to_json().encode())
        return str(art)

    good_art = build_art("good.py", GOOD_PROOF)
    res = StandaloneVerifier(re_verify_proofs=True).verify(good_art)
    assert not any("re-verification" in e for e in res.errors), \
        "genuine expression-bound proof must pass independent re-verification"

    forged = dict(GOOD_PROOF, transformed_expr="(bvmul x (_ bv3 8))")
    bad_art = build_art("forged.py", forged)
    res2 = StandaloneVerifier(re_verify_proofs=True).verify(bad_art)
    assert res2.passed is False
    assert any("re-verification" in e for e in res2.errors), \
        "a forged inequivalent claim must fail independent re-verification"


def test_verifier_local_chain_validation_ducktyped():
    from scripts.verifier.independent_chain import (
        VerifierCertificate, VerifierChain, validate_hash_chain,
    )
    c1 = VerifierCertificate("p1", "aaa", "bbb", {}, 0.0, "t", True)
    c2 = VerifierCertificate("p2", "bbb", "ccc", {}, 0.0, "t", True)
    chain = VerifierChain(certificates=[c1, c2])
    assert validate_hash_chain(chain) is True
    c3 = VerifierCertificate("p3", "xxx", "ccc", {}, 0.0, "t", True)
    broken = VerifierChain(certificates=[c1, c3])
    assert validate_hash_chain(broken) is False, \
        "broken linkage must fail under the verifier's own validation"


def test_parse_chain_strictness_matches_contract():
    from scripts.verifier.independent_chain import parse_chain
    try:
        parse_chain(["not", "a", "dict"])
        raise AssertionError("non-dict chain document must raise TypeError")
    except TypeError:
        pass
    try:
        parse_chain({"certificates": [{"pass_name": "x"}]})
        raise AssertionError("missing certificate fields must raise KeyError")
    except KeyError:
        pass
    parsed = parse_chain({"certificates": [{
        "pass_name": "p", "input_hash": "a", "output_hash": "b",
        "equivalence_proof": {}, "duration_ms": 1, "timestamp": 0,
        "validated": True,
    }]})
    assert len(parsed.certificates) == 1
    assert parsed.certificates[0].pass_name == "p"
