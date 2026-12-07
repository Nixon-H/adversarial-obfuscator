"""Regression tests for evidence-integrity bugs in benchmark tooling."""

from __future__ import annotations

import dis
import json
import re
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest

from irgen.compile import compile_py_to_ir
from scripts.adversarial_bench.generator import AdversarialTest
from scripts.adversarial_bench.suite import AdversarialTestSuite
from scripts.benchmark import ai_eval
from scripts.benchmark.ai_layer_bench import _extract_json, _static_metrics
from scripts.benchmark.feedback import BenchmarkFeedbackAnalyzer, WeaknessProfile
from scripts.benchmark.kern_agent_bench import run as kern_run
from scripts.benchmark.llm_api import LLMEvaluator
from scripts.benchmark.report import BenchmarkReport
from scripts.benchmark import lowering_perf
from scripts.benchmark.score_control import validated_for_control
from scripts.evaluation import deobf_models
from scripts.evaluation.ai_resistance import score_ai_resistance
from scripts.evaluation.binary_size import measure_size_overhead
from scripts.evaluation.economic_model import EconomicAttackModel
from scripts.evaluation.runtime_overhead import measure_execution_time
from scripts.evaluation.survivability_probes import probe_cfg, probe_watermark
from scripts.evaluation.unified_report import collect_binary_size_overhead
from scripts.io_research.equivalence import verify_equivalence
from scripts.io_research.ir_adapter import ir_to_branching_program, is_io_compatible
from scripts.longitudinal_tracking.tracker import LongitudinalTracker
from scripts.reproducibility.environment import compare_environments


def test_ai_resistance_no_response_is_invalid_not_resistance_evidence():
    result = score_ai_resistance("def f():\n    pass\n", None)

    # LA-476/482 semantic contract: transport failure is invalid evidence
    # (measurement failure), never resistance.  Same intent, honest keys.
    assert result["verdict"] == "invalid_evidence"
    assert result["resistance_score"] == 0


def test_ai_resistance_vacuous_patterns_do_not_inflate_score():
    source = "def alpha(x):\n    return x\n"

    result = score_ai_resistance(source, source)

    assert "non_ascii_identifiers_intact" not in result["details"]
    assert "mba_expressions_survived" not in result["details"]
    assert "decoy_functions_survived" not in result["details"]


def test_ai_resistance_counts_one_preserved_original_name():
    source = "def alpha(x):\n    return x\n"

    # copy-paste output: nothing was simplified, so the protection fully
    # survives -- under the semantic lattice this is verdict 'partial'
    # (behavior trivially matches because output IS the input, but the
    # constructs all survive).
    result = score_ai_resistance(source, source)

    assert result["verdict"] == "resisted"
    assert "copy_paste_no_deobfuscation" in result["details"]


def test_environment_comparison_ignores_volatile_timestamp():
    env_a = {"python_version": "3.13", "os": "Linux", "timestamp": "t1"}
    env_b = {"python_version": "3.13", "os": "Linux", "timestamp": "t2"}

    identical, differences = compare_environments(env_a, env_b)

    assert identical
    assert differences == {}


def test_runtime_overhead_reports_crashing_script_as_structured_evidence(tmp_path):
    failing = tmp_path / "failing.py"
    failing.write_text("raise SystemExit(1)\n", encoding="utf-8")

    # LA-472 replaced the old raise-and-discard-measurement contract with
    # structured failure evidence; this test used to pin the old behavior and
    # was red before LA-514.  A crashing artifact is measurable evidence, not
    # a harness exception.
    result = measure_execution_time(str(failing), iterations=1)
    assert result["successful_iterations"] == 0
    assert result["mean"] is None
    assert result["failures"][0]["kind"] == "nonzero_exit"
    assert result["failures"][0]["returncode"] == 1


def test_economic_cost_value_ratio_uses_cost_over_value():
    result = EconomicAttackModel().analyze({"total_hours": 10.0})
    break_even = result["break_even_analysis"]

    expected = result["total_attack_cost"] / break_even["total_value"]
    assert break_even["cost_vs_value_ratio"] == pytest.approx(expected, abs=0.0001)
    assert break_even["cost_vs_value_ratio"] < 1.0
    assert break_even["break_even"] is True


def test_feedback_history_accepts_bare_filename(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    analyzer = BenchmarkFeedbackAnalyzer()
    profile = WeaknessProfile(["entropy"], {"entropy": 0.2}, ["add_string_encoding"])

    analyzer.save_history(profile, "history.json")

    assert json.loads((tmp_path / "history.json").read_text(encoding="utf-8")) == [profile.to_dict()]


def _validation_payload(**overrides):
    meta = {
        "validated": True,
        "method": "held-out recovery correlation",
        "sample_size": 30,
        "spearman_rho": 0.7,
    }
    meta.update(overrides)
    return {"score_validation": meta}


def test_score_control_rejects_nan_correlation():
    assert not validated_for_control(_validation_payload(spearman_rho=float("nan")))


def test_score_control_rejects_nonfinite_confidence_bound():
    assert not validated_for_control(_validation_payload(ci_lower=float("nan")))


def test_io_equivalence_rejects_zero_samples():
    with pytest.raises(ValueError, match="num_samples"):
        verify_equivalence(SimpleNamespace(params=[], blocks=[]), SimpleNamespace(), num_samples=0)


def test_adversarial_report_elapsed_time_is_frozen_at_run_completion():
    suite = AdversarialTestSuite()
    suite.tests = [
        AdversarialTest("T-1", "proof", "edge_case", "x = 1\n", "none"),
    ]
    suite.run_all()

    first = suite.generate_report()["total_elapsed_ms"]
    time.sleep(0.03)
    second = suite.generate_report()["total_elapsed_ms"]

    assert second == first


def test_cfg_probe_ignores_comments_blank_lines_and_line_numbers():
    source = "def f(x):\n\n    # comment\n    if x:\n        return 1\n\n    return 0\n"

    assert probe_cfg(source) == 0.0


def test_watermark_probe_returns_zero_when_no_watermark_exists():
    assert probe_watermark("def f():\n    return 1\n") == 0.0


def test_binary_size_missing_input_is_invalid_not_infinite_overhead(tmp_path):
    present = tmp_path / "present.bin"
    present.write_bytes(b"1234")
    missing = tmp_path / "missing.bin"

    result = measure_size_overhead(str(present), str(missing))

    assert result["overhead_ratio"] is None
    assert result["overhead_percentage"] is None


def test_unified_binary_size_collector_skips_missing_inputs(tmp_path):
    present = tmp_path / "present.bin"
    present.write_bytes(b"1234")
    missing = tmp_path / "missing.bin"

    result = collect_binary_size_overhead(str(present), str(missing))

    assert result["status"] == "skipped"
    assert result["binary_size_overhead"] is None


def test_deobf_model_results_are_mapped_to_their_owning_future(tmp_path, monkeypatch):
    monkeypatch.setattr(deobf_models, "call_model", lambda *a, **k: "# clean\ndef decode():\n    return 1\n")
    monkeypatch.setattr(
        sys,
        "argv",
        ["deobf_models.py", "--model", "testmodel", "--output-dir", str(tmp_path)],
    )

    deobf_models.main()

    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    cell = report["testmodel"]["marshal_exec"]
    assert isinstance(cell, dict)
    assert "score" in cell
    assert cell["response_len"] > 0


def test_ai_layer_identifier_leakage_does_not_match_substrings():
    source = "def main():\n    return 1\n"
    artefact = "def remain():\n    return 1\n"

    metrics = _static_metrics("raw", source, artefact)

    assert "main" not in metrics["original_identifier_leaks"]
    assert metrics["ground_truth_leak_count"] == 0


def test_lowering_family_geomean_excludes_parity_mismatches(monkeypatch):
    cases = [
        {"family": "scalar", "op": "bad", "plain": lambda: 1, "shim": lambda: 1, "slow": False, "quiet": False},
        {"family": "scalar", "op": "good", "plain": lambda: 1, "shim": lambda: 1, "slow": False, "quiet": False},
    ]
    rows = iter([
        {"family": "scalar", "op": "bad", "ratio": 2.0, "ok": False},
        {"family": "scalar", "op": "good", "ratio": 4.0, "ok": True},
    ])
    monkeypatch.setattr(lowering_perf, "CASES", cases)
    monkeypatch.setattr(lowering_perf, "time_case", lambda *a, **k: next(rows))

    bundle = lowering_perf.run_benchmark(n=1, repeats=1)

    assert bundle["summary"]["scalar"]["valid_ops"] == 1
    assert bundle["summary"]["scalar"]["geomean"] == pytest.approx(4.0)


def test_lowering_strip_plain_arm_has_one_strip_call():
    case = next(c for c in lowering_perf.CASES if c["op"] == "str.strip")

    strip_ops = [ins for ins in dis.get_instructions(case["plain"]) if ins.argval == "strip"]

    assert len(strip_ops) == 1


def test_lowering_globals_shim_arm_calls_globals_once(monkeypatch):
    calls = []
    real = lowering_perf.shim._nxk_globals

    def counted():
        calls.append(1)
        return real()

    monkeypatch.setattr(lowering_perf.shim, "_nxk_globals", counted)
    case = next(c for c in lowering_perf.CASES if c["op"] == "globals")

    assert case["shim"]() is True
    assert len(calls) == 1


class _CompletedProcess:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def test_decompiler_success_scores_zero_not_perfect(monkeypatch):
    monkeypatch.setattr(ai_eval, "_shutil_which", lambda cmd: "/bin/tool" if cmd == "uncompyle6" else None)
    monkeypatch.setattr(ai_eval.subprocess, "run", lambda *a, **k: _CompletedProcess(returncode=0))

    result = ai_eval.measure_decompilation_resistance("def f():\n    return 1\n")

    assert result["decompiler_success"] is True
    assert result["score"] == 0.0


def test_pylint_severity_code_diagnostics_are_counted(monkeypatch):
    def fake_run(cmd, **kwargs):
        if cmd[2] == "pylint":
            return _CompletedProcess(stdout="x.py:1:0: C0114: Missing module docstring\nx.py:2:0: E0602: Undefined variable\n")
        raise AssertionError("unexpected tool")

    monkeypatch.setattr(ai_eval, "_shutil_which", lambda cmd: "/bin/tool" if cmd == "pylint" else None)
    monkeypatch.setattr(ai_eval.subprocess, "run", fake_run)

    result = ai_eval.measure_static_analysis_resistance("x = y\n")

    assert result["tool_results"]["pylint"]["warnings"] == 2
    assert result["total_warnings"] == 2


def test_mypy_summary_line_is_not_counted_as_a_second_error(monkeypatch):
    def fake_run(cmd, **kwargs):
        if cmd[2] == "mypy":
            return _CompletedProcess(stdout="x.py:1: error: Undefined name\nFound 1 error in 1 file (checked 1 source file)\n")
        raise AssertionError("unexpected tool")

    monkeypatch.setattr(ai_eval, "_shutil_which", lambda cmd: "/bin/tool" if cmd == "mypy" else None)
    monkeypatch.setattr(ai_eval.subprocess, "run", fake_run)

    result = ai_eval.measure_static_analysis_resistance("x = y\n")

    assert result["tool_results"]["mypy"]["warnings"] == 1


def test_kern_error_trial_has_invalid_scores_not_false_resistance(tmp_path, monkeypatch):
    artifact = tmp_path / "artifact.py"
    artifact.write_text("def main():\n    pass\n", encoding="utf-8")

    def fail_chat(*args, **kwargs):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr("scripts.benchmark.kern_agent_bench._kern_chat", fail_chat)
    args = SimpleNamespace(
        artifact=str(artifact), condition="neutral", model="test-model",
        max_rounds=1, max_tool_calls=1, max_tokens=10, timeout=1,
        max_tool_output=2000, compact_at_tokens=999999, compact_keep=1,
        compact_chars=100, context_warn_tokens=999999,
    )

    result = kern_run(args)

    assert result["status"] == "error"
    assert result["recall"] is None
    assert result["cracked"] is None
    assert result["name_count"] is None


def test_longitudinal_default_config_reads_project_baseline():
    tracker = LongitudinalTracker()
    baseline = tracker._load_baseline()
    with open("config/baseline_report.json", encoding="utf-8") as fh:
        expected = json.load(fh)

    assert tracker.config_dir.endswith("/config")
    assert not tracker.config_dir.endswith("/scripts/config")
    assert baseline.test_count == expected["test_count"]
    assert baseline.cli_flags == expected["cli_flags"]


def _compile_bp(source):
    function = compile_py_to_ir(source).functions[0]
    return ir_to_branching_program(function)


def test_ir_branching_program_resolves_chained_ssa_results():
    bp = _compile_bp("def f(a, b, c):\n    return (a + b) + c\n")

    assert bp is not None
    assert bp.evaluate([0] * 8, np.array([3.0, 4.0, 5.0])) == pytest.approx(12.0)


def test_ir_branching_program_uses_numeric_constants_in_add_and_sub():
    add_bp = _compile_bp("def f(a):\n    return a + 5\n")
    sub_bp = _compile_bp("def f(a):\n    return 10 - a\n")

    assert add_bp.evaluate([0] * 8, np.array([3.0])) == pytest.approx(8.0)
    assert sub_bp.evaluate([0] * 8, np.array([3.0])) == pytest.approx(7.0)


def test_ir_branching_program_uses_numeric_constants_in_multiplication():
    bp = _compile_bp("def f(a):\n    return 5 * a\n")

    assert bp.evaluate([0] * 8, np.array([3.0])) == pytest.approx(15.0)


def test_ir_adapter_rejects_comparisons_instead_of_miscopying_lhs():
    function = compile_py_to_ir("def f(a, b):\n    return a < b\n").functions[0]

    compatible, reason = is_io_compatible(function)

    assert not compatible
    assert "non-linear" in reason


def test_report_radar_receives_series_objects_not_raw_value_arrays():
    html = BenchmarkReport().generate_html({"overall": 0.5})

    assert "drawRadar('radar', radarMetrics, [d])" in html
    assert "drawRadar('radar', radarMetrics, [d.values])" not in html


def test_report_radar_javascript_executes_and_draws_series_objects(tmp_path):
    """LA-1503: execute the generated chart rather than pinning call text."""
    node = shutil.which("node")
    assert node, "node is required to execute the generated report JavaScript"
    html = BenchmarkReport().generate_html({
        "overall": 0.5,
        "naming_recovery": {"score": 0.1},
        "semantic_leakage": {"score": 0.2},
        "static_confusion": {"score": 0.3},
        "decompilation_resistance": {"score": 0.4},
        "complexity_impact": {"score": 0.5},
        "entropy": {"score": 0.6},
    })
    match = re.search(r"<script>\n(.*?)\n</script>", html, re.S)
    assert match, "generated HTML has no inline chart script"
    script = match.group(1)
    harness = r'''
const ops = [];
const ctx = new Proxy({}, {
  get(target, prop) {
    if (prop in target) return target[prop];
    return (...args) => ops.push([String(prop), args.length]);
  },
  set(target, prop, value) { target[prop] = value; return true; }
});
const canvas = {width: 500, height: 500, getContext: kind => kind === '2d' ? ctx : null};
const document = {getElementById: id => id === 'radar' ? canvas : null};
'''
    checker = r'''
if (!Array.isArray(radarData) || radarData.length !== 1) throw new Error('radar series missing');
if (!Array.isArray(radarData[0].values) || radarData[0].values.length !== 6) {
  throw new Error('series object does not carry six numeric slots');
}
const want = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6];
for (let i = 0; i < 6; i++) {
  if (Math.abs(radarData[0].values[i] - want[i]) > 1e-12) {
    throw new Error('radar data order drifted from metric labels');
  }
}
const count = name => ops.filter(op => op[0] === name).length;
if (count('clearRect') !== 1) throw new Error('canvas was not cleared exactly once');
if (count('fillText') !== 6) throw new Error('not all six metric labels rendered');
if (count('closePath') !== 1) throw new Error('series polygon was not closed');
if (count('fill') < 1 || count('stroke') < 1) throw new Error('series was not painted');
console.log(JSON.stringify({labels: count('fillText'), closePath: count('closePath')}));
'''
    js = tmp_path / "radar_probe.js"
    js.write_text(harness + script + checker, encoding="utf-8")
    proc = subprocess.run([node, str(js)], capture_output=True, text=True,
                          timeout=10)
    assert proc.returncode == 0, proc.stderr
    assert '"labels":6' in proc.stdout
    assert '"closePath":1' in proc.stdout


def test_ai_layer_json_extraction_survives_prose_braces_before_answer():
    text = 'I inspected {tool: output} and concluded:\n```json\n{"names": ["main"], "purpose": "loader"}\n```'

    assert _extract_json(text) == {"names": ["main"], "purpose": "loader"}


def test_llm_malformed_response_is_inconclusive_not_fabricated():
    # LA-1502: a malformed response means the model verdict is UNKNOWN.
    # Fabricating numerics from the protected code's length converted
    # invalid input into measurement-shaped evidence.
    evaluator = LLMEvaluator(use_tor=False)
    code = "x" * 1000
    response_text = "malformed " * 1000

    result = evaluator._parse_llm_response(response_text, code)

    assert result.get("inconclusive") is True
    assert result["_source"] == "malformed_response"
    assert "decompilation_success" not in result, \
        "no measurement numerics may be fabricated from invalid input"

def test_static_estimate_fallback_is_namespaced_not_measurement():
    # the static fallback is a feature, but its numerics must not occupy
    # the measurement fields where a consumer would read them as a model
    # verdict.
    evaluator = LLMEvaluator(use_tor=False)
    result = evaluator._estimate_from_static("x" * 1000, "unknown")
    assert result.get("inconclusive") is True
    assert result["_source"] == "static_estimate"
    assert "decompilation_success" not in result
    assert "static_estimates" in result, \
        "the estimate feature is preserved, namespaced"
    assert "decompilation_success" in result["static_estimates"]
