"""LA-643: knowledge base entries carry honest evidence basis.

The pre-fix recorded keyword/file presence as knowledge: test files
became 'failure patterns' for merely containing the words fail/error/
exception, verification reports counted as knowledge for parsing as
JSON, assumptions were raw regex captures.  Now: every entry declares
its evidence basis, failure entries require actual exception-assertion
or failure-mode test shapes, and reports contribute verdict content.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_schema_has_evidence_basis():
    from scripts.knowledge_base.database import KnowledgeEntry
    import dataclasses
    fields = {f.name for f in dataclasses.fields(KnowledgeEntry)}
    assert "evidence_basis" in fields


def test_keyword_presence_not_failure_pattern():
    src = open(ROOT + "/scripts/knowledge_base/database.py", encoding="utf-8").read()
    assert "pytest\\.raises\\(" in src or "pytest\.raises\(" in src, \
        "failure entries must require exception-assertion shapes"
    # the bare keyword scan is dead
    assert 're.finditer(r"(fail|error|exception)"' not in src, \
        "keyword-presence-as-knowledge survived -- that was LA-643"


def test_failure_entries_describe_tested_modes():
    from scripts.knowledge_base.database import SecurityKnowledgeBase
    kd = SecurityKnowledgeBase(ROOT)
    kd.scan_failures()
    for e in kd.entries:
        if e.category == "failure_pattern":
            assert e.evidence_basis == "tested_failure_modes"
            assert "references" not in e.description, \
                "keyword-count descriptions are noise, not knowledge"


def test_assumptions_honestly_unvalidated():
    from scripts.knowledge_base.database import SecurityKnowledgeBase
    kd = SecurityKnowledgeBase(ROOT)
    kd.scan_assumptions()
    for e in kd.entries:
        if e.category == "assumption":
            assert e.evidence_basis == "declared_unvalidated"


def test_verification_reports_extract_verdicts():
    src = open(ROOT + "/scripts/knowledge_base/database.py", encoding="utf-8").read()
    assert "verdict_bits" in src
    assert 'evidence_basis="report_content"' in src
