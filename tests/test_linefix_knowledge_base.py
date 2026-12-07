"""LA-644/645 regression pins: knowledge coverage depth + evidence time."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.knowledge_base.database import SecurityKnowledgeBase


def _mk_repo(tmp_path):
    tests = tmp_path / "tests"
    tests.mkdir()
    tf = tests / "test_x.py"
    tf.write_text("def test_fail_xyz():\n    try:\n        raise ValueError\n    except ValueError:\n        pass\n")
    old = time.time() - 86400 * 30
    os.utime(str(tf), (old, old))
    return tmp_path


def test_la644_depth_weighted_coverage(tmp_path):
    _mk_repo(tmp_path)
    kb = SecurityKnowledgeBase(str(tmp_path))
    cov = kb.knowledge_coverage()
    assert "depth_weighted_pct" in cov
    assert "category_depth" in cov
    assert "measurement_basis" in cov
    assert cov["depth_weighted_pct"] <= cov["coverage_pct"]


def test_la645_evidence_time_predates_scan(tmp_path):
    _mk_repo(tmp_path)
    kb = SecurityKnowledgeBase(str(tmp_path))
    kb.scan_failures()
    entries = getattr(kb, "entries", [])
    assert entries
    e = entries[0]
    assert e.evidence_time is not None
    assert e.evidence_time < e.timestamp


def test_la645_all_scan_sites_threaded():
    src = open("scripts/knowledge_base/database.py").read()
    assert src.count("evidence_time=_evidence_timestamp") == 5


def test_la645_dataclass_field():
    src = open("scripts/knowledge_base/database.py").read()
    assert "evidence_time: str | None = None" in src
