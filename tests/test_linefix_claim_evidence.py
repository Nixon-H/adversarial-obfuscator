"""LA-357 regression pins: claim evidence must be independent, typed,
and never self-certifying."""
import os
import sys
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

VER = os.path.join(os.path.dirname(__file__), "..", "scripts",
                   "claim_verifier", "verifier.py")


def test_claim_file_excluded():
    src = open(VER).read()
    assert "claim_file" in src
    assert "os.path.abspath(fpath) == claim_file" in src


def test_non_python_evidence_visible():
    src = open(VER).read()
    assert '.md", ".rst", ".txt"' in src or ".md" in src
    assert "is_doc" in src


def test_self_certification_behavioral():
    from scripts.claim_verifier.verifier import check_evidence
    from scripts.claim_verifier.detector import ClaimMatch
    d = tempfile.mkdtemp()
    claimf = os.path.join(d, "secure_boot.py")
    with open(claimf, "w") as fh:
        fh.write("# secure boot verified\ndef x():\n    pass\nclass Y: pass\n")
    m = ClaimMatch(claim_text="secure boot verified", pattern_regex="x",
                   category="c", severity="high", description="d",
                   evidence_hint="e", file_match=claimf)
    ev = check_evidence(m, d)
    assert not any(ev.values()), "claim file must not self-certify"


def test_independent_evidence_behavioral():
    from scripts.claim_verifier.verifier import check_evidence
    from scripts.claim_verifier.detector import ClaimMatch
    d = tempfile.mkdtemp()
    claimf = os.path.join(d, "mod.py")
    with open(claimf, "w") as fh:
        fh.write("# quantum sieve resistance\n")
    with open(os.path.join(d, "test_quantum_sieve_resistance.py"), "w") as fh:
        # LA-1364: `assert True` is vacuous and is deliberately not evidence.
        # Independent test evidence must contain a substantive assertion.
        fh.write("def quantum_sieve_resistance(sample):\n"
                 "    return sample.hex()\n"
                 "EXPECTED = '78'\n"
                 "def test_q():\n"
                 "    assert quantum_sieve_resistance(b'x') == EXPECTED"
                 "  # quantum sieve resistance\n")
    m = ClaimMatch(claim_text="quantum sieve resistance", pattern_regex="x",
                   category="c", severity="high", description="d",
                   evidence_hint="e", file_match=claimf)
    ev = check_evidence(m, d)
    assert ev["has_test"] is True


def test_vacuous_test_file_is_not_independent_evidence():
    """LA-1364 hardened the evidence contract this regression file relies on:
    a file named like a test whose only assertion is `assert True` verifies
    nothing and must not certify the claim."""
    from scripts.claim_verifier.verifier import check_evidence
    from scripts.claim_verifier.detector import ClaimMatch
    d = tempfile.mkdtemp()
    claimf = os.path.join(d, "mod.py")
    with open(claimf, "w") as fh:
        fh.write("# quantum sieve resistance\n")
    with open(os.path.join(d, "test_quantum_sieve_resistance.py"), "w") as fh:
        fh.write("def test_q():\n    assert True  # quantum sieve resistance\n")
    m = ClaimMatch(claim_text="quantum sieve resistance", pattern_regex="x",
                   category="c", severity="high", description="d",
                   evidence_hint="e", file_match=claimf)
    ev = check_evidence(m, d)
    assert ev["has_test"] is False


def test_markdown_documentation_counts():
    from scripts.claim_verifier.verifier import check_evidence
    from scripts.claim_verifier.detector import ClaimMatch
    d = tempfile.mkdtemp()
    claimf = os.path.join(d, "mod.py")
    with open(claimf, "w") as fh:
        fh.write("# zeta shielding active\n")
    os.makedirs(os.path.join(d, "docs"))
    with open(os.path.join(d, "docs", "design.md"), "w") as fh:
        fh.write("zeta shielding active because reasons\n")
    m = ClaimMatch(claim_text="zeta shielding active", pattern_regex="x",
                   category="c", severity="high", description="d",
                   evidence_hint="e", file_match=claimf)
    ev = check_evidence(m, d)
    assert ev["has_documentation"] is True
