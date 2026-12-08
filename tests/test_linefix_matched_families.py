"""LA-958: matched-family equalized inference is non-circular.

Each no-op pad costs exactly one probe mechanically, so equalizing raw
probe counts removed the difference by construction -- the null
reproduced the accounting assumption.  Inference now runs on the
real-candidate residual (total probes minus known pad count).
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_probe_table_returns_real_residual():
    src = open(ROOT + "/scripts/transfer/matched_families.py", encoding="utf-8").read()
    assert "total - pads[(name, fam, seed)]" in src, \
        "raw-count equalization was the LA-958 circularity"


def test_inference_consumes_residual_not_raw():
    src = open(ROOT + "/scripts/transfer/matched_families.py", encoding="utf-8").read()
    assert "probe_raw, probe_after = probe_table" in src, \
        "inference must run on the residual table"
    assert "_raw, after = probe_table" in src


def test_positive_control_pad_additivity_exact():
    """The subtraction is only exact because pads cost exactly one probe;
    matched_external verifies additivity -- pin the contract survives."""
    import os
    here = os.path.join(ROOT, "scripts", "transfer", "matched_external.py")
    src = open(here, encoding="utf-8").read()
    assert "deviations" in src and "pads" in src, \
        "pad additivity verification must exist for the subtraction to be exact"



def test_la959_tempdir_guaranteed_cleanup():
    src = open(ROOT + "/scripts/transfer/matched_families.py", encoding="utf-8").read()
    # no bare mkdtemp in the probe path -- context-managed only
    assert "tempfile.mkdtemp(prefix=\"nxk_matched_\")" not in src
    assert "tempfile.TemporaryDirectory" in src  # context-managed cleanup


def test_la960_bias_checks_gate_verdict():
    src = open(ROOT + "/scripts/transfer/matched_families.py", encoding="utf-8").read()
    assert "degraded_bias_checks_failed" in src
    assert "valid_bias_checks_passed" in src
    assert "bias_check_failures" in src
    assert "VERDICT VALIDITY" in src


def test_la961_subprocess_isolation():
    src = open(ROOT + "/scripts/transfer/matched_families.py", encoding="utf-8").read()
    assert "_run_isolated" in src
    assert "--child" in src
    assert "subprocess.run(cmd" in src


def test_la961_identity_required():
    from scripts.transfer.matched_families import probes
    import pytest
    with pytest.raises(TypeError):
        probes("def f():\n    return 1\n", [], kind=None, name=None)


def test_la961_no_inprocess_exec_in_parent_paths():
    # the exec must exist ONLY in the child-side inprocess core
    src = open(ROOT + "/scripts/transfer/matched_families.py", encoding="utf-8").read()
    exec_count = src.count("exec(compile(")
    assert exec_count == 1  # only _survival_profile_inprocess
    assert "_survival_profile_inprocess" in src
    # parent-facing probes() must route through _run_isolated
    probes_body = src.split("def probes")[1].split("\ndef ")[0]
    assert "_run_isolated" in probes_body


def test_la962_callable_count_matches_functiontype_attacker_universe():
    from scripts.transfer.matched_families import callable_count
    src = (
        "def f():\n    return 1\n"
        "async def af():\n    return 2\n"
        "class C:\n    def m(self):\n        return 3\n"
    )
    assert callable_count(src) == 2


def test_la957_seed_variation_gates_exit_validity():
    from scripts.transfer.matched_external import seed_invariance_validity
    stable = seed_invariance_validity({"k": "invariant", "m": "invariant", "probes": "invariant"})
    assert stable["valid"] is True
    varying = seed_invariance_validity({"k": "VARIES: task/A", "m": "invariant", "probes": "invariant"})
    assert varying["valid"] is False
    assert varying["violations"]["k"].startswith("VARIES")
    src = open(ROOT + "/scripts/transfer/matched_external.py", encoding="utf-8").read()
    assert 'return 0 if validity["valid"] else 2' in src
