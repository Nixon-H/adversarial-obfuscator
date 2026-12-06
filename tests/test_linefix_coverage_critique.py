"""LA-882/898: circular textual heuristics honestly labeled.

LA-898: threat 'coverage' is keyword presence -- circular in an
obfuscator codebase where 'obfuscat' appears everywhere.
LA-882: self-critique hard questions were answered by superficial
regex/count heuristics with predetermined pessimistic verdicts.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_threat_coverage_basis_labeled():
    src = open(ROOT + "/scripts/threat_coverage/mapper.py", encoding="utf-8").read()
    assert "textual_keyword_presence_not_threat_mitigation" in src, \
        "keyword presence is not threat mitigation -- LA-898"
    assert "validated_against_attacks" in src


def test_circularity_documented():
    src = open(ROOT + "/scripts/threat_coverage/mapper.py", encoding="utf-8").read()
    assert "trivially contains" in src or "circular" in src.lower(), \
        "consumers must know coverage is circular in this codebase"


def test_critique_circular_verdict_removed():
    src = open(ROOT + "/scripts/self_critique/engine.py", encoding="utf-8").read()
    assert "all {count} lack explicit evidence verification" not in src, \
        "the pessimistic-either-way verdict was LA-882's fabrication"
    assert "CRITIQUE_MEASUREMENT_BASIS" in src


def test_positive_control_entries_still_build():
    """The coverage machinery still produces entries -- honestly labeled."""
    from scripts.threat_coverage.mapper import CoverageEntry
    e = CoverageEntry(threat="t", features=["f"], metrics=["m"], verifications=["v"])
    d = e.to_dict()
    assert d["measurement_basis"] == "textual_keyword_presence_not_threat_mitigation"
    assert d["validated_against_attacks"] is False
    assert e.is_covered() is True  # presence semantics preserved, honestly labeled
