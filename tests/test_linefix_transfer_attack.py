"""LA-906/907: transfer attack honors its artifact-only threat model.

LA-906: apply() read target['ground_truth'] and target['vectors'] --
the 'frozen artifact' attack re-read evaluator knowledge at measurement
time.  LA-907: weight calibration and confirmation used the SAME test
vectors, so resistance was circularly measured against the calibration
target.
"""
import re
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _apply_code():
    src = open(ROOT + "/scripts/transfer/attack.py", encoding="utf-8").read()
    lines = src.splitlines()
    code = "\n".join(l for l in lines if not l.strip().startswith("#"))
    code = re.sub(r"# LA-90[67][^\n]*", "", code)
    return code[code.index("    def apply"):]


def test_apply_never_reads_target_ground_truth():
    assert 'target["ground_truth"]' not in _apply_code(), \
        "reading target ground truth at measurement time was LA-906"


def test_apply_never_reads_target_vectors():
    assert 'target["vectors"]' not in _apply_code(), \
        "confirmation must use frozen holdout vectors, never target vectors"


def test_vectors_split_calibration_holdout():
    src = open(ROOT + "/scripts/transfer/attack.py", encoding="utf-8").read()
    assert "frozen_vectors" in src and "holdout" in src, \
        "using one vector set for calibration AND confirmation was LA-907"
    assert 'calib_only["vectors"]' in src, \
        "calibration must consume only the calibration half"


def test_positive_control_frozen_artifact_shape():
    """Develop-freezing must produce the artifact fields apply needs."""
    src = open(ROOT + "/scripts/transfer/attack.py", encoding="utf-8").read()
    for field in ("frozen_vectors", "frozen_constants", "gt_feats", "gt_names"):
        assert field in src, f"artifact missing {field} -- apply cannot be artifact-only"
