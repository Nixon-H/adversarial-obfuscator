"""LA-1602 pins: the z3 symbolic lane is synthetic self-test evidence.

The runner does not extract constraints from the target bytes.  Tests must
therefore pin the provenance label and downstream exclusion instead of
accepting any completed/failed output as binary attack coverage.
"""

import importlib.util
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.redteam.symbolic_runner import run_symbolic_attack
from scripts.redteam.unified_attack import RedTeamReport, _compute_security_score


def test_target_bytes_do_not_create_symbolic_measurement_evidence(tmp_path):
    if importlib.util.find_spec("z3") is None:
        return
    first = tmp_path / "first.bin"
    second = tmp_path / "second.bin"
    first.write_bytes(b"\x7fELF" + b"A" * 100)
    second.write_bytes(b"not an elf at all" + b"B" * 100)
    out_a = tmp_path / "a"
    out_b = tmp_path / "b"
    ra = run_symbolic_attack(str(first), str(out_a))
    rb = run_symbolic_attack(str(second), str(out_b))
    assert ra["status"] == rb["status"] == "completed"
    assert ra["synthetic_self_test"] is True
    assert rb["synthetic_self_test"] is True
    projection_a = {k: ra[k] for k in ("constraints_solved", "path_count", "recovery_rate")}
    projection_b = {k: rb[k] for k in ("constraints_solved", "path_count", "recovery_rate")}
    assert projection_a == projection_b
    constraints_a = [s["constraint"] for s in ra["solutions"]]
    constraints_b = [s["constraint"] for s in rb["solutions"]]
    assert constraints_a == constraints_b, \
        "different target bytes yield the same hardcoded constraints; this is not target-derived measurement"
    persisted = json.loads((out_a / "symbolic_results.json").read_text())
    assert persisted["synthetic_self_test"] is True


def test_synthetic_symbolic_lane_is_excluded_from_combined_security_score():
    report = RedTeamReport(
        symbolic_result={
            "status": "completed", "recovery_rate": 1.0,
            "synthetic_self_test": True,
        }
    )
    score, attacks = _compute_security_score(report)
    assert score is None
    assert attacks == 0


def test_real_symbolic_measurement_would_still_count_when_provenance_absent():
    report = RedTeamReport(
        symbolic_result={"status": "completed", "recovery_rate": 0.5}
    )
    score, attacks = _compute_security_score(report)
    assert score == 50.0
    assert attacks == 1
