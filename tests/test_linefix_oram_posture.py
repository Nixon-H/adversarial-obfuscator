"""LA-060 regression pins: the ORAM component must be honestly disclosed
as a shuffled array — never presented as oblivious RAM."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_security_posture_disclosed_at_implementation():
    src = open(os.path.join(REPO, "native", "core.cpp")).read()
    assert "NOT oblivious RAM" in src
    assert "LA-060" in src


def test_architecture_doc_scopes_oram_honestly():
    src = open(os.path.join(REPO, "docs", "ARCHITECTURE.md")).read()
    assert "position-shuffled array" in src or "NOT oblivious RAM" in src


def test_no_unqualified_oram_protection_claims():
    """The word 'oblivious' must not appear as a claim about what the
    component provides without the negation."""
    src = open(os.path.join(REPO, "native", "core.cpp")).read()
    for line in src.splitlines():
        if "oblivious" in line.lower() and "ORAM" in line:
            assert "NOT" in line or "not" in line, \
                f"unqualified obliviousness claim: {line.strip()[:80]}"
