"""LA-678/LA-683: detector fail-open and stale-artifact measurement.

LA-678: absent scripts tree returned manipulation score 0.0 (perfect);
unparseable files aborted or vanished from coverage.  Now inconclusive
with unverified_file findings.  LA-683: flag-effect measurement hashed
a repo-level fossil no step of the measured build writes -- every flag
measured the same stale artifact.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_absent_tree_inconclusive():
    from scripts.manipulation_detector.detector import MetricManipulationDetector
    d = MetricManipulationDetector.__new__(MetricManipulationDetector)
    d.scripts_dir = "/nonexistent-tree-xyz-never-exists"
    d.findings = []
    d.adversarial_mutations = []
    r = d.scan_all()
    assert r.get("inconclusive") is True
    assert r.get("manipulation_score") is None, \
        "absent tree must never report a numeric -- zero read as clean"


def test_unparseable_file_unverified(tmp_path):
    import os
    (tmp_path / "bad.py").write_text("def broken(:\n")
    (tmp_path / "good.py").write_text("x = 1\n")
    from scripts.manipulation_detector.detector import MetricManipulationDetector
    d = MetricManipulationDetector(str(tmp_path))
    d.scan_all()
    unv = [f for f in d.findings if f.metric_type == "unverified_file"]
    assert len(unv) == 1, "the unparseable file must surface as unverified"


def test_real_scan_still_works():
    """Positive control: scanning the real scripts tree completes."""
    import os
    from scripts.manipulation_detector.detector import MetricManipulationDetector
    d = MetricManipulationDetector(os.path.join(ROOT, "scripts"))
    r = d.scan_all()
    assert not r.get("inconclusive"), "a present tree must scan conclusively"
    assert r.get("manipulation_score") is not None


def test_flag_effect_hashes_workspace_artifact():
    src = open(ROOT + "/scripts/measure_flag_effect.py", encoding="utf-8").read()
    assert 'os.path.join(work, "staged.py")' in src, \
        "the measured artifact must be the one this build emitted"
    assert 'os.path.join(ROOT, "build", "payload_obfuscated.py")' not in src, \
        "hashing the shared repo-level fossil was LA-683"
