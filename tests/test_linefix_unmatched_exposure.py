"""LA-516: unmatched plaintext appearances counted as zero exposure.

Plaintext that appears and never disappears -- the worst-case memory
exposure outcome -- had no closing event, so duration arithmetic
dropped the window entirely: never wiping plaintext yielded perfect-
looking exposure metrics.  Now unmatched appearances count exposure
to the end of the observation window and surface explicitly.
"""
import sys
import time

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_unmatched_appearance_counts_exposure():
    from scripts.exposure.tracker import ExposureTracker
    t = ExposureTracker()
    t.record_appearance("c", "f", b"data")
    time.sleep(0.005)
    assert t.get_exposure_duration("c", "f") > 0, \
        "never-wiped plaintext must count as exposure, not zero"


def test_unmatched_surfaced_explicitly():
    from scripts.exposure.tracker import ExposureTracker
    t = ExposureTracker()
    t.record_appearance("c", "f", b"data")
    unmatched = t.get_unmatched_appearances()
    assert any(u[0] == "c" and u[1] == "f" for u in unmatched)


def test_matched_pair_not_unmatched():
    """Positive control: properly wiped plaintext is not flagged."""
    from scripts.exposure.tracker import ExposureTracker
    t = ExposureTracker()
    t.record_appearance("c", "f", b"d")
    t.record_disappearance("c", "f", b"d")
    assert t.get_unmatched_appearances() == []


def test_report_flags_critical():
    from scripts.exposure.tracker import ExposureTracker
    from scripts.exposure.metric import PlaintextExposureMetric
    t = ExposureTracker()
    t.record_appearance("microjit", "secret_fn", b"key material")
    report = PlaintextExposureMetric(t).generate_report()
    assert any("never disappeared" in r for r in report.recommendations), \
        "report must surface never-wiped plaintext as critical"
