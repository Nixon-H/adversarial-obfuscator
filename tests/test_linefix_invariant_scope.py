"""LA-625 regression pins: coherent invariant scope and fresh runs.

Pre-fix every whole-codebase check invented its own exclusion list: relay was
always skipped, obfuscator disappeared only from the metric scan, and tests
were in scope for some checks but not others.  A reused engine also retained
report state as an implementation accident rather than an explicit isolation
contract.  These pins make the canonical scope and per-run freshness visible.
"""

import os

from scripts.invariant_engine.engine import (
    CANONICAL_PYTHON_SCOPE,
    InvariantResult,
    InvariantViolation,
    SecurityInvariantEngine,
)


def _write(path, text="x = 1\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _violation_source() -> str:
    return (
        "def verify_blob():\n"
        "    # validate proof check\n"
        "    return True\n"
        "\n"
        "def fallible():\n"
        "    try:\n"
        "        return 1\n"
        "    except Exception:\n"
        "        pass\n"
        "\n"
        "METRICS = {\n"
        "    \"score\": 7,\n"
        "}\n"
    )


def test_canonical_file_walk_includes_production_and_excludes_nonproduction(tmp_path):
    included = [
        "src/real.py",
        "obfuscator/core.py",
        "relay/helper.py",
        "encrypt/elf.py",
    ]
    excluded = [
        "tests/test_bad.py",
        "docs/generated.py",
        "examples/example.py",
        "fixtures/fixture.py",
        "pydeobsbench/probe.py",
        "re-bench/evidence.py",
        "audit/note.py",
        "build/generated.py",
        "relay/target/generated.py",
        "native/test_core_abi.py",
    ]
    for rel in included + excluded:
        _write(tmp_path / rel)

    engine = SecurityInvariantEngine(root_dir=str(tmp_path))
    found = {os.path.relpath(path, str(tmp_path)) for path in engine._find_py_files()}

    for rel in included:
        assert rel in found, "%s is executable production scope" % rel
    for rel in excluded:
        assert rel not in found, "%s is test/generated/documentation evidence, not invariant scope" % rel


def test_whole_codebase_checks_share_scope_and_cover_obfuscator_and_relay(tmp_path):
    for package in ("obfuscator", "relay"):
        _write(tmp_path / package / "probe.py", _violation_source())
    # Same violation text in a pytest tree is a deliberate counterexample and
    # must not contaminate production invariant measurement.
    _write(tmp_path / "tests" / "test_counterexamples.py", _violation_source())

    engine = SecurityInvariantEngine(root_dir=str(tmp_path))
    checks = [
        engine._check_no_tautological_proof(),
        engine._check_no_hardcoded_metrics(),
        engine._check_no_silent_fallback(),
        engine._check_no_undocumented_assumptions(),
    ]

    for result in checks:
        assert result.scope == CANONICAL_PYTHON_SCOPE
        assert any(v.file_path == "obfuscator/probe.py" for v in result.violations), (
            "%s must include obfuscator" % result.invariant_name
        )
        assert any(v.file_path == "relay/probe.py" for v in result.violations), (
            "%s must include relay Python" % result.invariant_name
        )
        assert not any(v.file_path.startswith("tests/") for v in result.violations)


def test_report_scope_is_explicit_and_feature_wiring_scope_is_distinct(tmp_path):
    # Minimal pipeline wiring files let the feature check execute without
    # crashing; the scope assertion is the point of this pin.
    _write(tmp_path / "scripts" / "build.py", "def main():\n    pass\n")
    _write(tmp_path / "scripts" / "stages" / "__init__.py", "")

    result = SecurityInvariantEngine(root_dir=str(tmp_path)).verify_invariants()

    assert result["scan_scope"] == CANONICAL_PYTHON_SCOPE
    for name in (
        "no_tautological_proof",
        "no_hardcoded_metrics",
        "no_silent_fallback",
        "no_undocumented_assumptions",
    ):
        assert result["invariant_results"][name]["scope"] == CANONICAL_PYTHON_SCOPE
    feature_scope = result["invariant_results"]["no_feature_unreachable"]["scope"]
    assert "pipeline wiring only" in feature_scope


def test_reused_engine_drops_manual_stale_report_state(tmp_path):
    engine = SecurityInvariantEngine(root_dir=str(tmp_path))
    stale_violation = InvariantViolation(
        invariant_name="stale_prior_run",
        severity="LOW",
        file_path="old.py",
        line_number=1,
        description="state injected before a later verification run",
        code_snippet="",
    )
    engine.report.invariant_results["stale_prior_run"] = InvariantResult(
        invariant_name="stale_prior_run",
        passed=False,
        violations=[stale_violation],
        checks_performed=1,
    )
    engine.report.violations_found = 99

    first_report = engine.report
    result = engine.verify_invariants()

    assert engine.report is not first_report, "each run must construct a fresh measurement report"
    assert "stale_prior_run" not in result["invariant_results"]
    expected = sum(len(r["violations"]) for r in result["invariant_results"].values())
    assert result["violations_found"] == expected
    assert result["violations_found"] != 99


def test_repeated_verify_calls_do_not_duplicate_or_accumulate(tmp_path):
    _write(tmp_path / "src" / "probe.py", _violation_source())
    engine = SecurityInvariantEngine(root_dir=str(tmp_path))

    first = engine.verify_invariants()
    second = engine.verify_invariants()

    assert first is not second
    assert first["violations_found"] == second["violations_found"]
    for name in first["invariant_results"]:
        before = [v["file_path"] + ":" + str(v["line_number"]) + v["description"]
                  for v in first["invariant_results"][name]["violations"]]
        after = [v["file_path"] + ":" + str(v["line_number"]) + v["description"]
                 for v in second["invariant_results"][name]["violations"]]
        assert before == after
        assert len(after) == len(set(after)), "repeated runs must not duplicate rows"
