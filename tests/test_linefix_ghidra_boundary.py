"""LA-600/601/602 regression pins: Ghidra boundary measurement honesty."""

import sys

sys.path.insert(0, ".")


def test_la600_no_true_masking_and_fail_closed_exit():
    src = open("scripts/ghidra_boundary_check.sh").read()
    body = src[src.index("analyzeHeadless"):]
    # scan live lines, not comments: the failure-masking form is a command
    # ending in "|| true"; the LA-600 comment mentions it in prose
    live = [l for l in body.splitlines() if l.strip() and not l.strip().startswith("#")]
    assert not any(l.rstrip().endswith("|| true") for l in live), \
        "analyzer invocations must not be masked"
    assert "exit 5" in src, "missing reports must fail closed"
    assert "INCOMPLETE" in src


def test_la600_missing_ghidra_distinct_exit():
    src = open("scripts/ghidra_boundary_check.sh").read()
    assert "exit 4" in src, "missing analyzeHeadless keeps distinct exit 4"


def test_la601_full_function_coverage():
    src = open("scripts/ghidra_scripts/BigFnSurvey.java").read()
    assert "done >= 8" not in src, "arbitrary 8-function cap removed"
    assert "sz < 200" not in src, "size floor excluding small functions removed"
    assert "functions_total" in src and "bytes_covered_pct" in src
    assert "coverage_note" in src


def test_la601_needle_semantics_honest():
    src = open("scripts/ghidra_scripts/BigFnSurvey.java").read()
    assert "substring matches indicating textual presence" in src


def test_la602_exact_match_preferred_and_typed():
    src = open("scripts/ghidra_scripts/DecompileProbe.java").read()
    assert 'matchKind = "exact"' in src
    assert 'matchKind = "substring_approximate"' in src
    assert "match_kind" in src


def test_la602_call_graph_evidence():
    src = open("scripts/ghidra_scripts/DecompileProbe.java").read()
    assert "getCalledFunctions" in src, "real call-graph evidence required"
    assert "called_syscall_primitives" in src
    assert "probe_evidence_note" in src
