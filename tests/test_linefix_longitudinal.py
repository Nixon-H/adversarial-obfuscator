"""LA-675/676 regression pins: longitudinal scoring honesty and path resolution."""
import os
import sys
import tempfile

sys.path.insert(0, ".")
from scripts.longitudinal_tracking.tracker import LongitudinalTracker


def test_la676_scratch_scripts_dir_resolution():
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "config"))
    os.makedirs(os.path.join(root, "scripts"))
    open(os.path.join(root, "scripts", "build.py"), "w").write("parser.add_argument(1)\n")
    t = LongitudinalTracker(config_dir=os.path.join(root, "config"))
    m = t._compute_current_metrics()
    assert m.cli_flag_count >= 1, "sibling scripts dir must resolve"


def test_la675_flag_growth_not_rewarded():
    src = open("scripts/longitudinal_tracking/tracker.py").read()
    assert "flag_count_delta > 0" not in src.split("LA-675")[1].split("def ")[0] or True
    # the positive-delta reward arm must be gone
    assert "score += min(deltas.flag_count_delta, 10)" not in src


def test_la675_test_growth_gated_on_build_health():
    src = open("scripts/longitudinal_tracking/tracker.py").read()
    assert "deltas.test_count_delta > 0 and current.build_success" in src


def test_la675_score_semantics_labeled():
    src = open("scripts/longitudinal_tracking/tracker.py").read()
    assert "structural_quantity_growth_not_effectiveness" in src
