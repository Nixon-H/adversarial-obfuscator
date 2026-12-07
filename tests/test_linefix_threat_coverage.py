"""LA-899/900 regression pins: code-token evidence, real-test verification."""
import sys

sys.path.insert(0, ".")
from scripts.threat_coverage.mapper import ThreatCoverageMapper


def _tree(tmp_path):
    import os
    os.makedirs(tmp_path / "tests", exist_ok=True)
    os.makedirs(tmp_path / "scripts", exist_ok=True)
    return tmp_path


def test_la899_comment_mention_no_feature(tmp_path):
    root = _tree(tmp_path)
    (root / "scripts" / "mod.py").write_text("# this module encrypts everything\nx = 1\n")
    m = ThreatCoverageMapper(root=str(root))
    m.scan_scripts_for_features()
    total = sum(len(v) for v in m._features_cache.values())
    assert total == 0


def test_la899_real_identifier_counts(tmp_path):
    root = _tree(tmp_path)
    (root / "scripts" / "mod.py").write_text("def encrypt_payload():\n    pass\n")
    m = ThreatCoverageMapper(root=str(root))
    m.scan_scripts_for_features()
    total = sum(len(v) for v in m._features_cache.values())
    assert total >= 1


def test_la900_keyword_only_excluded(tmp_path):
    root = _tree(tmp_path)
    (root / "tests" / "test_fake.py").write_text("# redteam angr verification\nx = 1\n")
    m = ThreatCoverageMapper(root=str(root))
    m.scan_for_verifications()
    re_files = m._verifications_cache.get("reverse_engineering", set())
    assert not any("test_fake" in f for f in re_files)


def test_la900_real_test_counts(tmp_path):
    root = _tree(tmp_path)
    (root / "tests" / "test_real.py").write_text("def test_redteam_resistance():\n    assert True\n")
    m = ThreatCoverageMapper(root=str(root))
    m.scan_for_verifications()
    re_files = m._verifications_cache.get("reverse_engineering", set())
    assert any("test_real" in f for f in re_files)
