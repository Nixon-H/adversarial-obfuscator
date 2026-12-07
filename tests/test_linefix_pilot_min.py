"""LA-978 regression pins: pilot measurement semantics honesty."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la978_cross_seed_measured():
    src = open(ROOT + "/scripts/transfer/pilot_min.py", encoding="utf-8").read()
    assert "cross_seed_top1_agreement" in src
    assert "generate_variant(src, 1," in src  # second independent seed


def test_la978_semantics_declared():
    src = open(ROOT + "/scripts/transfer/pilot_min.py", encoding="utf-8").read()
    assert "measurement_semantics" in src
    assert "calibration only" in src
    assert "not_measured" in src


def test_la978_behavioral_rows():
    from scripts.transfer.pilot_min import run
    rows = run(hard=False)
    assert rows
    r0 = rows[0]
    assert isinstance(r0["cross_seed_top1_agreement"], bool)
    assert "not_measured" in r0["measurement_semantics"]
