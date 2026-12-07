"""LA-963: constant-split denominator honesty.

The denominator gate compared each profile object to itself -- 1.0 by
construction, validating nothing.  And builds whose extraction returned
not-ok silently vanished rather than surfacing as exclusions.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_extraction_failures_surfaced_not_dropped():
    src = open(ROOT + "/scripts/transfer/run_const_split.py", encoding="utf-8").read()
    assert "extraction_failed.append" in src, \
        "silently dropping extraction failures was LA-963"
    assert '"extraction_failures": extraction_failed' in src


def test_circular_gate_relabeled():
    src = open(ROOT + "/scripts/transfer/run_const_split.py", encoding="utf-8").read()
    assert "self_score_definitional" in src, \
        "the self-comparison is definitional, not validation"
    assert "extraction_coverage" in src


def test_positive_control_failures_carry_reasons():
    src = open(ROOT + "/scripts/transfer/run_const_split.py", encoding="utf-8").read()
    assert '"reason": "extraction_not_ok:' in src or "extraction_not_ok: %s" in src, \
        "exclusions must carry the extraction failure reason"



def test_la964_gates_invalidate_endpoint():
    src = open(ROOT + "/scripts/transfer/run_const_split.py", encoding="utf-8").read()
    assert "INVALID ENDPOINT" in src
    assert "endpoint_valid" in src
    assert "gate_failures" in src
    assert "ungated_verdict_diagnostic_only" in src


def test_la965_string_gate_not_vacuous():
    src = open(ROOT + "/scripts/transfer/run_const_split.py", encoding="utf-8").read()
    assert "string_measured = bool(string_vals)" in src


def test_la966_full_grid_explicit():
    src = open(ROOT + "/scripts/transfer/run_const_split.py", encoding="utf-8").read()
    assert "full_grid" in src
    assert "unmeasured_reason" in src
    assert "absent is not zero" in src


def test_const_split_coverage_key_hashable():
    # pre-existing bug: coverage[list(key)] was unhashable
    src = open(ROOT + "/scripts/transfer/run_const_split.py", encoding="utf-8").read()
    assert "coverage[list(key)]" not in src
    assert "coverage['%s,%s' % key]" in src


def test_la964965966_behavioral(tmp_path):
    from scripts.transfer.run_const_split import run, ARM_ORDER
    rep = run(str(tmp_path), max_programs=1)
    assert "endpoint_valid" in rep
    assert isinstance(rep["gate_failures"], list)
    assert isinstance(rep["unmeasured_cells"], list)
    full = ["%s>%s" % (a, b) for a in ARM_ORDER for b in ARM_ORDER]
    assert all(k in rep["aggregate"] for k in full)
    if rep["gate_failures"]:
        assert "INVALID ENDPOINT" in rep["verdict"]
        assert rep["endpoint_valid"] is False
