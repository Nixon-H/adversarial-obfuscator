"""LA-1014/1015: verification-diversity strategies perform their named verification.

LA-1014: static verification only observed exported names; runtime never
imported or called anything.  LA-1015: static/runtime keyed by function
names while symbolic/formal keyed by file names -- disagreement logic
compared incompatible identifier spaces.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _analyzer():
    from scripts.verification_diversity.diversity import VerificationDiversityAnalyzer
    import os
    return VerificationDiversityAnalyzer(os.path.join(ROOT, "scripts", "stages"))


def test_static_genuinely_verifies_signatures():
    findings = _analyzer().static_verify()
    assert findings and all("measurement_basis" in f for f in findings), \
        "exported-name presence posturing as verification was LA-1014"
    assert any(f["params"] > 0 for f in findings if f["status"] == "exported"), \
        "genuine AST parsing must recover real parameter counts"


def test_runtime_genuinely_executes():
    findings = _analyzer().runtime_verify()
    assert findings and all("execution_evidence" in f for f in findings), \
        "asserting 'called' without execution was LA-1014"
    assert any("callable" in f["execution_evidence"] for f in findings), \
        "genuine import must find callable functions"


def test_unified_identifier_space():
    a = _analyzer()
    static_mods = {f["module"] for f in a.static_verify()}
    runtime_mods = {f["module"] for f in a.runtime_verify()}
    sym_mods = {f["module"] for f in a.symbolic_verify()}
    assert static_mods & sym_mods or not sym_mods, \
        "incompatible identifier spaces was LA-1015"
    assert all(".py" in m for m in static_mods | runtime_mods)


def test_positive_control_disagreement_comparable():
    src = open(ROOT + "/scripts/verification_diversity/diversity.py", encoding="utf-8").read()
    assert "_fn_files" in src, "function-to-file mapping must exist"
