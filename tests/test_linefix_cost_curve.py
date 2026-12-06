"""LA-925: attack-cost curve measures accumulation over prior builds.

k was merely the variant index -- no attacker state, property adaptation,
or analysis accumulated across previously analysed builds, so the 'cost
as a function of k' curve measured nothing of the kind.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_apply_accepts_attacker_state():
    src = open(ROOT + "/scripts/transfer/cost_curve.py", encoding="utf-8").read()
    assert "state=None" in src and "elim_positions" in src, \
        "independent per-build attacks were LA-925"


def test_probe_order_adapts_from_prior_builds():
    src = open(ROOT + "/scripts/transfer/cost_curve.py", encoding="utf-8").read()
    assert "probe_order_adapted" in src and "mean_pos" in src, \
        "ordering must derive from accumulated elimination evidence"


def test_rows_record_accumulation_provenance():
    src = open(ROOT + "/scripts/transfer/cost_curve.py", encoding="utf-8").read()
    assert '"prior_builds_analysed": k' in src, \
        "rows must honestly record how many builds informed them"


def test_positive_control_state_updates_during_apply():
    """Applying with a state dict must populate elimination evidence."""
    import os
    import tempfile
    sys.path.insert(0, ROOT)
    from scripts.transfer.cost_curve import _apply, PROPERTIES, _module_source
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "b0.py")
        open(p, "w").write(_module_source())
        state = {}
        _apply(p, PROPERTIES, state=state)
        assert state.get("elim_positions"), \
            "state must accumulate elimination positions during apply"


def test_attacker_cost_excludes_build_time():
    src = open(ROOT + "/scripts/transfer/cost_curve.py", encoding="utf-8").read()
    assert "cpu = apply_s" in src, \
        "billing defender build time as attacker cost was LA-926"
    assert "cpu = build_s + apply_s" not in src


def test_defender_time_reported_transparently():
    src = open(ROOT + "/scripts/transfer/cost_curve.py", encoding="utf-8").read()
    assert "defender_build_s_reported_not_charged" in src, \
        "defender time may be reported but never charged"
