"""
test_runtime_truth.py

Tests for Runtime Truth Monitoring (Feature 193).

LA-1444 evidence model: runtime truth evidence is EXECUTED-STAGE runtime
trace evidence.  Stages genuinely execute through the monitor's tracing
machinery (sys.settrace instrumentation); the emitted runtime-truth events
-- stage_entered / assertion_evaluated / validation_fired / exception_raised /
stage_exited -- are the evidence.  Static source shape (assertion counts,
function shapes, source keywords) is never affirmative evidence: it is only
the interpretation layer that maps executed lines back to validation sites.

Negative controls pinned here:
- an uninstrumented execution (no tracer) produces zero truth events;
- a stage whose source is full of assertions but which never executes
  produces zero runtime evidence and scores zero truth;
- a stage that exits before its assertions is measurably vacuous, which the
  static model could not distinguish from a validated one.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.runtime_truth.monitor import (
    ActualEvidence,
    GapAnalysis,
    IntendedExecution,
    RuntimeTruthEvent,
    RuntimeTruthMonitor,
    StageTracer,
    TruthTraceRecorder,
)


# ---------------------------------------------------------------------------
# Helpers -- real executable stage modules written to disk and imported.
# ---------------------------------------------------------------------------

def _write_scripts_tree(root, build_py: str, stages: dict) -> str:
    """Write a minimal scripts/ tree: build.py plus stages/stage_*.py modules.

    NOTE: the directory must be named ``stages`` -- the pre-LA-1444 tests
    wrote fixture files into a ``phases`` directory the monitor never scans,
    so the missing-file negative control passed for the wrong reason.
    """
    scripts_dir = os.path.join(str(root), "scripts")
    stages_dir = os.path.join(scripts_dir, "stages")
    os.makedirs(stages_dir, exist_ok=True)
    with open(os.path.join(scripts_dir, "build.py"), "w") as f:
        f.write(build_py)
    for fname, source in stages.items():
        with open(os.path.join(stages_dir, fname), "w") as f:
            f.write(source)
    return scripts_dir


def _import_module(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


VALIDATING_STAGE = '''
def stage_alpha(opts):
    data = opts.get("data", [])
    assert isinstance(data, list)
    total = sum(data)
    assert total >= 0, "negative totals unsupported"
    if total > 100:
        raise ValueError("overflow validation")
    return {"total": total}
'''

EARLY_EXIT_STAGE = '''
def stage_beta(opts):
    if opts.get("skip"):
        return None
    assert opts.get("required") is not None
    assert isinstance(opts.get("required"), (int, float))
    return True
'''

FAILING_STAGE = '''
def stage_gamma(opts):
    mode = opts.get("mode")
    assert mode == "valid", "mode must be valid"
    return True
'''

UNVALIDATED_STAGE = '''
def stage_delta(opts):
    # No assertions, no validations: returns success unconditionally.
    return {"ok": True}
'''


def _load_stage(tmp_path, filename: str, source: str, funcname: str):
    path = os.path.join(str(tmp_path), filename)
    with open(path, "w") as f:
        f.write(source)
    mod = _import_module(path, filename[:-3])
    return getattr(mod, funcname), path


# ---------------------------------------------------------------------------
# Event/recorder unit surface
# ---------------------------------------------------------------------------

class TestRuntimeTruthEvent:
    def test_roundtrip_serialization(self):
        ev = RuntimeTruthEvent(
            event_type="assertion_evaluated", stage_name="stage_alpha",
            module_path="/x/stage_alpha.py", sequence=3, timestamp=1.5,
            detail={"site": "assert@4", "line": 4},
        )
        d = ev.to_dict()
        assert d["event"] == "assertion_evaluated"
        assert d["stage"] == "stage_alpha"
        assert d["seq"] == 3
        back = RuntimeTruthEvent.from_dict(d)
        assert back.event_type == "assertion_evaluated"
        assert back.detail["site"] == "assert@4"


class TestTruthTraceRecorder:
    def test_sequence_numbers_monotonic(self):
        rec = TruthTraceRecorder()
        e1 = rec.record("stage_entered", "s", "/m.py")
        e2 = rec.record("stage_exited", "s", "/m.py")
        assert e2.sequence == e1.sequence + 1

    def test_jsonl_streaming_roundtrip(self, tmp_path):
        trace_path = os.path.join(str(tmp_path), "trace.jsonl")
        rec = TruthTraceRecorder(trace_path=trace_path)
        rec.record("stage_entered", "stage_a", "/m.py", extra="x")
        rec.record("stage_exited", "stage_a", "/m.py", outcome="returned")
        rec.close()
        rows = [json.loads(line) for line in open(trace_path) if line.strip()]
        assert len(rows) == 2
        assert rows[0]["event"] == "stage_entered"
        assert rows[1]["detail"]["outcome"] == "returned"
        loaded = TruthTraceRecorder.load_events(trace_path)
        assert len(loaded) == 2
        assert loaded[0]["event"] == "stage_entered"

    def test_missing_trace_file_loads_empty(self, tmp_path):
        missing = os.path.join(str(tmp_path), "nope.jsonl")
        assert TruthTraceRecorder.load_events(missing) == []


# ---------------------------------------------------------------------------
# Core behavioral evidence: stages genuinely execute through the tracer.
# ---------------------------------------------------------------------------

class TestTracedExecution:
    def test_instrumented_execution_emits_truth_events(self, tmp_path):
        fn, _ = _load_stage(tmp_path, "stage_alpha.py", VALIDATING_STAGE, "stage_alpha")
        monitor = RuntimeTruthMonitor()
        execution = monitor.execute_stage_traced(fn, {"data": [1, 2, 3]})
        kinds = [e["event"] for e in execution["events"]]
        assert "stage_entered" in kinds
        assert "stage_exited" in kinds
        assert kinds.count("assertion_evaluated") == 2, \
            "both assertions really executed and must be traced"
        exited = [e for e in execution["events"] if e["event"] == "stage_exited"]
        assert exited[0]["detail"]["outcome"] == "returned"
        assert exited[0]["detail"]["lines_executed"] > 0
        assert execution["outcome"] == "returned"
        assert execution["result"] == {"total": 6}

    def test_uninstrumented_execution_emits_no_truth_events(self, tmp_path):
        """Negative control: the SAME stage executed without the tracer must
        produce zero truth events -- events come from traced execution, not
        from the mere existence of the stage or its source shape."""
        fn, path = _load_stage(tmp_path, "stage_alpha.py", VALIDATING_STAGE, "stage_alpha")
        recorder = TruthTraceRecorder()
        # Plain, uninstrumented execution -- the stage really runs:
        result = fn({"data": [1, 2, 3]})
        assert result == {"total": 6}
        assert recorder.events == [], \
            "uninstrumented execution must produce no truth events"
        # And no other recorder observes anything either:
        events_before = len(recorder.events)
        tracerless = RuntimeTruthMonitor()
        assert not hasattr(tracerless, "_passive_events")  # no passive collection
        assert len(recorder.events) == events_before == 0
        # Positive control in the same test: once traced, events appear.
        monitor = RuntimeTruthMonitor()
        execution = monitor.execute_stage_traced(fn, {"data": [1, 2, 3]}, recorder=recorder)
        assert len(recorder.events) > 0
        assert any(e["event"] == "stage_entered" for e in execution["events"])

    def test_event_ordering_entered_before_exited(self, tmp_path):
        fn, _ = _load_stage(tmp_path, "stage_alpha.py", VALIDATING_STAGE, "stage_alpha")
        monitor = RuntimeTruthMonitor()
        execution = monitor.execute_stage_traced(fn, {"data": [5]})
        events = execution["events"]
        seqs = [e["seq"] for e in events]
        assert seqs == sorted(seqs), "event sequence numbers must be monotonic"
        first = events[0]["event"]
        last = events[-1]["event"]
        assert first == "stage_entered"
        assert last == "stage_exited"
        entered_idx = seqs[0]
        for e in events:
            if e["event"] == "assertion_evaluated":
                assert e["seq"] > entered_idx

    def test_assertion_failure_is_runtime_evidence(self, tmp_path):
        fn, _ = _load_stage(tmp_path, "stage_gamma.py", FAILING_STAGE, "stage_gamma")
        monitor = RuntimeTruthMonitor()
        execution = monitor.execute_stage_traced(fn, {"mode": "invalid"})
        assert execution["outcome"] == "raised"
        assert isinstance(execution["exception"], AssertionError)
        exited = [e for e in execution["events"] if e["event"] == "stage_exited"]
        assert exited, "an unwinding stage must still emit stage_exited"
        assert exited[0]["detail"]["outcome"] == "raised"
        assert exited[0]["detail"].get("unwind_exception") == "AssertionError"

    def test_passing_assertion_does_not_unwind(self, tmp_path):
        fn, _ = _load_stage(tmp_path, "stage_gamma.py", FAILING_STAGE, "stage_gamma")
        monitor = RuntimeTruthMonitor()
        execution = monitor.execute_stage_traced(fn, {"mode": "valid"})
        assert execution["outcome"] == "returned"
        exited = [e for e in execution["events"] if e["event"] == "stage_exited"]
        assert exited[0]["detail"]["outcome"] == "returned"
        # The assertion really executed -- and passed.
        kinds = [e["event"] for e in execution["events"]]
        assert "assertion_evaluated" in kinds

    def test_early_exit_leaves_assertions_unexecuted(self, tmp_path):
        """The discrimination the static model cannot make: the assertion
        sites exist in the source either way, but only the runtime trace
        knows they never executed."""
        fn, _ = _load_stage(tmp_path, "stage_beta.py", EARLY_EXIT_STAGE, "stage_beta")
        monitor = RuntimeTruthMonitor()
        skipped = monitor.execute_stage_traced(fn, {"skip": True})
        exited = [e for e in skipped["events"] if e["event"] == "stage_exited"][0]
        assert exited["detail"]["assertion_sites_total"] == 2
        assert exited["detail"]["assertion_sites_executed"] == 0, \
            "early exit means zero assertions executed despite two sites in source"
        # Positive control in the same test: without the early exit both execute.
        full = monitor.execute_stage_traced(fn, {"skip": False, "required": 3})
        exited_full = [e for e in full["events"] if e["event"] == "stage_exited"][0]
        assert exited_full["detail"]["assertion_sites_executed"] == 2

    def test_validation_raise_fires_at_runtime(self, tmp_path):
        fn, _ = _load_stage(tmp_path, "stage_alpha.py", VALIDATING_STAGE, "stage_alpha")
        monitor = RuntimeTruthMonitor()
        execution = monitor.execute_stage_traced(fn, {"data": [200]})
        kinds = [e["event"] for e in execution["events"]]
        assert "exception_raised" in kinds
        exited = [e for e in execution["events"] if e["event"] == "stage_exited"][0]
        assert exited["detail"]["outcome"] == "raised"
        assert exited["detail"].get("unwind_exception") == "ValueError"
        # Both assertions still executed before the validation failure.
        assert exited["detail"]["assertion_sites_executed"] == 2

    def test_stage_exited_carries_site_totals(self, tmp_path):
        """The static site map is the interpretation layer, embedded in the
        trace by the tracer -- analysis needs no file access."""
        fn, _ = _load_stage(tmp_path, "stage_alpha.py", VALIDATING_STAGE, "stage_alpha")
        monitor = RuntimeTruthMonitor()
        execution = monitor.execute_stage_traced(fn, {"data": [1]})
        exited = [e for e in execution["events"] if e["event"] == "stage_exited"][0]
        assert exited["detail"]["assertion_sites_total"] == 2
        assert "validation_sites_total" in exited["detail"]
        assert exited["detail"]["duration_s"] >= 0.0

    def test_tracer_restores_previous_trace_function(self, tmp_path):
        fn, _ = _load_stage(tmp_path, "stage_delta.py", UNVALIDATED_STAGE, "stage_delta")
        def sentinel(frame, event, arg):
            return None

        sys.settrace(sentinel)
        try:
            monitor = RuntimeTruthMonitor()
            monitor.execute_stage_traced(fn, {})
            assert sys.gettrace() is sentinel, \
                "the tracer must restore the pre-existing trace function, not clobber it"
        finally:
            sys.settrace(None)

    def test_internally_caught_assertion_is_still_a_failure(self, tmp_path):
        """An assertion that fails at runtime is a validation failure even
        when the stage catches and tolerates it -- counting only unwinding
        failures would launder swallowed assertions into validation passes."""
        source = (
            "def stage_swallow(opts):\n"
            "    try:\n"
            "        assert False, 'caught internally'\n"
            "    except AssertionError:\n"
            "        pass\n"
            "    return True\n"
        )
        scripts_dir = _write_scripts_tree(
            tmp_path,
            "def main():\n    stage_swallow(opts)\n",
            {"stage_swallow.py": source},
        )
        path = os.path.join(scripts_dir, "stages", "stage_swallow.py")
        mod = _import_module(path, "stage_swallow")
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        execution = monitor.execute_stage_traced(mod.stage_swallow, {})
        assert execution["outcome"] == "returned"  # it really did tolerate the failure
        result = monitor.record_runtime_truth(trace_events=execution["events"])
        gap_map = {g["stage_name"]: g["gap_type"] for g in result["gaps"]}
        assert gap_map.get("stage_swallow") == "assertion_failed"
        ev = result["actual_evidence"][0]
        assert ev["assertion_failures"] == 1

    def test_internally_caught_nonassertion_is_normal_return(self, tmp_path):
        """Discrimination control: a caught NON-assertion exception is
        ordinary control flow -- the stage returns normally and is not
        failure-gapped."""
        source = (
            "def stage_catch(opts):\n"
            "    assert opts is not None\n"
            "    try:\n"
            "        raise ValueError('tolerated')\n"
            "    except ValueError:\n"
            "        pass\n"
            "    return True\n"
        )
        fn, _ = _load_stage(tmp_path, "stage_catch.py", source, "stage_catch")
        monitor = RuntimeTruthMonitor()
        execution = monitor.execute_stage_traced(fn, {})
        assert execution["outcome"] == "returned"
        exited = [e for e in execution["events"] if e["event"] == "stage_exited"][0]
        assert exited["detail"]["outcome"] == "returned"
        assert "AssertionError" not in exited["detail"]["exception_types"]

    def test_multiline_assert_is_traced(self, tmp_path):
        source = (
            "def stage_ml(opts):\n"
            "    assert (opts.get('x')\n"
            "            is not None), 'multi-line'\n"
            "    return True\n"
        )
        fn, _ = _load_stage(tmp_path, "stage_ml.py", source, "stage_ml")
        monitor = RuntimeTruthMonitor()
        execution = monitor.execute_stage_traced(fn, {"x": 1})
        kinds = [e["event"] for e in execution["events"]]
        assert "assertion_evaluated" in kinds

    def test_sys_exit_records_validation_and_unwind(self, tmp_path):
        source = (
            "import sys\n"
            "def stage_exit(opts):\n"
            "    if opts.get('fail'):\n"
            "        sys.exit(1)\n"
            "    return True\n"
        )
        fn, _ = _load_stage(tmp_path, "stage_exit.py", source, "stage_exit")
        monitor = RuntimeTruthMonitor()
        execution = monitor.execute_stage_traced(fn, {"fail": True})
        exited = [e for e in execution["events"] if e["event"] == "stage_exited"][0]
        assert exited["detail"]["outcome"] == "raised"
        assert exited["detail"]["unwind_exception"] == "SystemExit"
        fired = [e for e in execution["events"] if e["event"] == "validation_fired"]
        assert any(e["detail"]["kind"] == "sys.exit" for e in fired)

    def test_helper_frame_assertions_credit_stage(self, tmp_path):
        """Validation factored into module-local helpers is still measured:
        helper frames in the stage module credit the active invocation."""
        source = (
            "def _check(v):\n"
            "    assert v > 10, 'too small'\n"
            "\n"
            "def stage_helped(opts):\n"
            "    _check(opts.get('v', 0))\n"
            "    return True\n"
        )
        fn, _ = _load_stage(tmp_path, "stage_helped.py", source, "stage_helped")
        monitor = RuntimeTruthMonitor()
        execution = monitor.execute_stage_traced(fn, {"v": 20})
        exited = [e for e in execution["events"] if e["event"] == "stage_exited"][0]
        assert exited["detail"]["assertion_sites_executed"] == 1
        execution_fail = monitor.execute_stage_traced(fn, {"v": 5})
        exited_fail = [e for e in execution_fail["events"] if e["event"] == "stage_exited"][0]
        assert exited_fail["detail"]["outcome"] == "raised"
        assert exited_fail["detail"]["unwind_exception"] == "AssertionError"

    def test_pipeline_lane_traces_plain_stage_calls(self, tmp_path):
        """The production lane mechanism: with the tracer installed over a
        stages directory, PLAIN (unwrapped) stage calls -- exactly how
        build.py invokes them -- emit truth events."""
        stages_dir = os.path.join(str(tmp_path), "stages")
        os.makedirs(stages_dir)
        for fname, src in (("stage_alpha.py", VALIDATING_STAGE), ("stage_delta.py", UNVALIDATED_STAGE)):
            with open(os.path.join(stages_dir, fname), "w") as f:
                f.write(src)
        alpha = getattr(_import_module(os.path.join(stages_dir, "stage_alpha.py"), "stage_alpha"), "stage_alpha")
        delta = getattr(_import_module(os.path.join(stages_dir, "stage_delta.py"), "stage_delta"), "stage_delta")
        recorder = TruthTraceRecorder()
        tracer = StageTracer(recorder, stage_dirs=(stages_dir,))
        tracer.install()
        try:
            alpha({"data": [1, 2]})   # plain call, no monitor wrapper
            delta({})
        finally:
            tracer.uninstall()
        kinds_by_stage = {}
        for e in recorder.events:
            kinds_by_stage.setdefault(e.stage_name, []).append(e.event_type)
        assert "stage_entered" in kinds_by_stage.get("stage_alpha", [])
        assert "assertion_evaluated" in kinds_by_stage.get("stage_alpha", [])
        assert "stage_exited" in kinds_by_stage.get("stage_alpha", [])
        assert "stage_entered" in kinds_by_stage.get("stage_delta", [])
        # Negative control for the lane: after uninstall, plain calls emit nothing.
        count_before = len(recorder.events)
        alpha({"data": [3]})
        assert len(recorder.events) == count_before, \
            "once the tracer is gone, execution is uninstrumented and silent"


# ---------------------------------------------------------------------------
# record_runtime_truth: evidence derived from emitted events, never static shape
# ---------------------------------------------------------------------------

BUILD_PY_TWO_STAGES = (
    "def main():\n"
    "    stage_alpha(opts)\n"
    "    if opts.enable_beta:\n"
    "        stage_beta(opts)\n"
)


class TestRuntimeEvidenceModel:
    def _tree(self, tmp_path):
        return _write_scripts_tree(
            tmp_path,
            BUILD_PY_TWO_STAGES,
            {
                "stage_alpha.py": VALIDATING_STAGE,
                "stage_beta.py": EARLY_EXIT_STAGE,
            },
        )

    def _execute(self, scripts_dir, stage_file, func, opts):
        path = os.path.join(scripts_dir, "stages", stage_file)
        mod = _import_module(path, stage_file[:-3])
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        return monitor.execute_stage_traced(getattr(mod, func), opts)

    def test_no_execution_means_zero_truth_despite_static_assertions(self, tmp_path):
        """CENTRAL LA-1444 negative control: the stage files are full of
        assertions, but nothing executed -- so truth is zero and every
        intended stage is gapped.  The pre-fix model scored exactly this
        static shape as runtime evidence."""
        scripts_dir = self._tree(tmp_path)
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        result = monitor.record_runtime_truth()
        assert result["truth_score"] == 0.0
        assert result["intended_execution"], "intent parsing is legitimate static evidence"
        for ev in result["actual_evidence"]:
            assert ev["traced"] is False
            assert ev["assertions_executed"] == 0
            assert ev["evidence_kind"].startswith("none")
        gap_types = {g["gap_type"] for g in result["gaps"]}
        assert "no_runtime_trace" in gap_types
        names = {g["stage_name"] for g in result["gaps"] if g["gap_type"] == "no_runtime_trace"}
        assert {"stage_alpha", "stage_beta"} <= names

    def test_executed_stage_scores_truthful(self, tmp_path):
        scripts_dir = self._tree(tmp_path)
        execution = self._execute(scripts_dir, "stage_alpha.py", "stage_alpha", {"data": [1, 2]})
        execution2 = self._execute(scripts_dir, "stage_beta.py", "stage_beta", {"required": 1})
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        result = monitor.record_runtime_truth(
            trace_events=execution["events"] + execution2["events"]
        )
        assert result["truth_score"] > 0.0
        ev_map = {e["stage_name"]: e for e in result["actual_evidence"]}
        assert ev_map["stage_alpha"]["traced"] is True
        assert ev_map["stage_alpha"]["completed"] is True
        assert ev_map["stage_alpha"]["assertions_executed"] == 2
        assert ev_map["stage_alpha"]["evidence_kind"] == "executed runtime trace"
        assert ev_map["stage_beta"]["traced"] is True
        bad_gaps = [g for g in result["gaps"] if g["stage_name"] in ("stage_alpha", "stage_beta")]
        assert bad_gaps == [], f"fully validated stages must not be gapped: {bad_gaps}"

    def test_partial_execution_gaps_only_unexecuted(self, tmp_path):
        scripts_dir = self._tree(tmp_path)
        execution = self._execute(scripts_dir, "stage_alpha.py", "stage_alpha", {"data": [1]})
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        result = monitor.record_runtime_truth(trace_events=execution["events"])
        gap_map = {g["stage_name"]: g["gap_type"] for g in result["gaps"]}
        assert "stage_alpha" not in gap_map
        assert gap_map.get("stage_beta") == "no_runtime_trace"
        assert 0.0 < result["truth_score"] < 100.0

    def test_vacuous_validation_gap_from_runtime_trace(self, tmp_path):
        scripts_dir = self._tree(tmp_path)
        execution = self._execute(scripts_dir, "stage_beta.py", "stage_beta", {"skip": True})
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        result = monitor.record_runtime_truth(trace_events=execution["events"])
        gap_map = {g["stage_name"]: g["gap_type"] for g in result["gaps"]}
        assert gap_map.get("stage_beta") == "vacuous_validation", \
            "executed but early-exited: assertions never ran -- invisible to static evidence"

    def test_assertion_failure_gap_from_runtime_trace(self, tmp_path):
        scripts_dir = self._tree(tmp_path)
        # add the failing stage to the tree and to build.py intent
        stages_dir = os.path.join(scripts_dir, "stages")
        with open(os.path.join(stages_dir, "stage_beta.py"), "w") as f:
            f.write(FAILING_STAGE.replace("stage_gamma", "stage_beta"))
        execution = self._execute(scripts_dir, "stage_beta.py", "stage_beta", {"mode": "bogus"})
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        result = monitor.record_runtime_truth(trace_events=execution["events"])
        gap_map = {g["stage_name"]: g["gap_type"] for g in result["gaps"]}
        assert gap_map.get("stage_beta") == "assertion_failed"

    def test_trace_file_consumption(self, tmp_path):
        """The production artifact lane: events streamed to JSONL during a
        traced run are the monitor's evidence input."""
        scripts_dir = self._tree(tmp_path)
        trace_path = os.path.join(str(tmp_path), "runtime_truth_trace.jsonl")
        recorder = TruthTraceRecorder(trace_path=trace_path)
        # execute through the streaming recorder
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        path = os.path.join(scripts_dir, "stages", "stage_alpha.py")
        mod = _import_module(path, "stage_alpha")
        monitor.execute_stage_traced(mod.stage_alpha, {"data": [4, 5]}, recorder=recorder)
        recorder.close()
        assert os.path.exists(trace_path)
        result = monitor.record_runtime_truth(trace_path=trace_path)
        ev_map = {e["stage_name"]: e for e in result["actual_evidence"]}
        assert ev_map["stage_alpha"]["traced"] is True
        assert ev_map["stage_alpha"]["completed"] is True
        assert result["trace_source"]["events"] > 0
        assert result["trace_source"]["path"] == trace_path

    def test_truth_score_zero_without_events_on_real_tree(self):
        """On the real repository tree, a scan with no traced run is honest:
        no runtime truth can be claimed from source shape alone."""
        monitor = RuntimeTruthMonitor(
            scripts_dir=os.path.join(os.path.dirname(__file__), "..", "scripts")
        )
        result = monitor.record_runtime_truth()
        assert result["truth_score"] == 0.0
        assert result["intended_execution"], "the intent parse of the real tree is non-empty"
        for ev in result["actual_evidence"]:
            assert ev["traced"] is False


# ---------------------------------------------------------------------------
# Intended-execution parsing (legitimately static: it is the PLAN, not evidence)
# ---------------------------------------------------------------------------

class TestIntendedExecutionParsing:
    def test_dataclass(self):
        ie = IntendedExecution(
            stage_name="stage_test", line_number=42,
            call_expression="stage_test(opts)", enabled_by_flag="test-flag",
        )
        assert ie.stage_name == "stage_test"
        assert ie.line_number == 42

    def test_bare_call_has_no_controlling_flag(self, tmp_path):
        scripts_dir = _write_scripts_tree(
            tmp_path,
            'parser.add_argument("--enable-x")\ndef main():\n    stage_x(opts)\n',
            {"stage_x.py": "def stage_x(opts):\n    assert opts\n"},
        )
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        result = monitor.record_runtime_truth()
        assert result["intended_execution"][0]["enabled_by_flag"] is None

    def test_guarded_call_detects_controlling_flag(self, tmp_path):
        scripts_dir = _write_scripts_tree(
            tmp_path,
            'parser.add_argument("--enable-x")\n'
            "def main():\n"
            "    if opts.enable_x:\n"
            "        stage_x(opts)\n",
            {"stage_x.py": "def stage_x(opts):\n    assert opts\n"},
        )
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        result = monitor.record_runtime_truth()
        flagged = [i for i in result["intended_execution"] if i["stage_name"] == "stage_x"]
        assert flagged, "guarded stage_x call not detected"
        assert flagged[0]["enabled_by_flag"] == "enable_x"

    def test_nested_if_test_call_uses_outer_guard(self, tmp_path):
        scripts_dir = _write_scripts_tree(
            tmp_path,
            "def main():\n"
            "    if opts.enable_g:\n"
            "        if not stage_g(opts):\n"
            "            sys.exit(1)\n",
            {"stage_g.py": "def stage_g(opts):\n    return True\n"},
        )
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        result = monitor.record_runtime_truth()
        flagged = [i for i in result["intended_execution"] if i["stage_name"] == "stage_g"]
        assert flagged, "nested stage_g call not detected"
        assert flagged[0]["enabled_by_flag"] == "enable_g"

    def test_real_tree_intent_parse(self):
        monitor = RuntimeTruthMonitor(
            scripts_dir=os.path.join(os.path.dirname(__file__), "..", "scripts")
        )
        result = monitor.record_runtime_truth()
        assert len(result["intended_execution"]) > 0
        for intent in result["intended_execution"]:
            assert "stage_name" in intent
            assert "line_number" in intent


class TestRuntimeTruthMonitorNegative:
    def test_empty_scripts_dir(self, tmp_path):
        monitor = RuntimeTruthMonitor(scripts_dir=str(tmp_path))
        result = monitor.record_runtime_truth()
        assert result["truth_score"] == 0.0
        assert result["intended_execution"] == []
        assert result["actual_evidence"] == []

    def test_no_build_py(self, tmp_path):
        os.makedirs(os.path.join(str(tmp_path), "stages"), exist_ok=True)
        monitor = RuntimeTruthMonitor(scripts_dir=str(tmp_path))
        result = monitor.record_runtime_truth()
        assert result["intended_execution"] == []

    def test_build_py_syntax_error(self, tmp_path):
        with open(os.path.join(str(tmp_path), "build.py"), "w") as f:
            f.write("this is not python {{{")
        monitor = RuntimeTruthMonitor(scripts_dir=str(tmp_path))
        result = monitor.record_runtime_truth()
        assert result["intended_execution"] == []

    def test_gap_for_missing_stage_file(self, tmp_path):
        """The stage file genuinely does not exist in ``stages/`` -- the
        pre-LA-1444 version of this test wrote to a ``phases/`` directory
        the scanner never reads, so the file was always missing for the
        wrong reason and the control was vacuous."""
        scripts_dir = _write_scripts_tree(
            tmp_path,
            "def main():\n    stage_missing_test(opts)\n",
            {},  # no stage modules at all
        )
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        result = monitor.record_runtime_truth()
        gaps = [g for g in result["gaps"] if g.get("gap_type") == "missing_stage_file"]
        assert gaps, "a called stage with no implementing module must be diagnosed"
        assert gaps[0]["stage_name"] == "stage_missing_test"

    def test_present_stage_file_not_missing(self, tmp_path):
        """Positive control for the missing-file diagnosis: when the module
        exists, the missing-stage-file gap must NOT fire."""
        scripts_dir = _write_scripts_tree(
            tmp_path,
            "def main():\n    stage_present(opts)\n",
            {"stage_present.py": "def stage_present(opts):\n    return True\n"},
        )
        monitor = RuntimeTruthMonitor(scripts_dir=scripts_dir)
        result = monitor.record_runtime_truth()
        missing = [g for g in result["gaps"] if g.get("gap_type") == "missing_stage_file"]
        assert missing == []


class TestDataclasses:
    def test_actual_evidence_runtime_fields(self):
        ae = ActualEvidence(
            stage_name="stage_test",
            traced=True,
            invocations=1,
            completed=True,
            lines_executed=12,
            assertion_sites_total=3,
            assertions_executed=2,
            validation_sites_total=1,
            validations_executed=0,
            assertion_failures=0,
            evidence_kind="executed runtime trace",
        )
        assert ae.traced is True
        assert ae.assertions_executed == 2

    def test_gap_analysis_dataclass(self):
        ga = GapAnalysis(
            stage_name="stage_test", intended=True,
            has_evidence=False, gap_type="no_runtime_trace",
            description="test gap",
        )
        assert ga.gap_type == "no_runtime_trace"


class TestProductionLaneEndToEnd:
    def test_real_stage_execution_through_production_wiring(self, tmp_path):
        """End-to-end production lane: the exact wiring build.py installs
        (TruthTraceRecorder streaming to BUILD_DIR/runtime_truth_trace.jsonl,
        StageTracer over scripts/stages) executes the REAL stage_runtime_truth
        verification stage.  The emitted events must become the analysis
        evidence -- including the honestly mid-flight state of the analyzing
        stage itself."""
        import subprocess
        build_dir = os.path.join(str(tmp_path), "build")
        driver = r'''
import json
import os
import sys
sys.path.insert(0, os.getcwd())
from scripts.runtime_truth.monitor import StageTracer, TruthTraceRecorder
from scripts.common import ROOT, BUILD_DIR

recorder = TruthTraceRecorder(
    trace_path=os.path.join(BUILD_DIR, "runtime_truth_trace.jsonl"))
tracer = StageTracer(recorder, stage_dirs=(os.path.join(ROOT, "scripts", "stages"),))
tracer.install()

class Args:
    runtime_truth = True

# Load the stage module by file path rather than through the scripts.stages
# package: the lane evidence must not depend on the import health of every
# unrelated stage module in the package init chain.  The real pipeline's
# wiring -- tracer install, plain stage execution, trace consumption -- is
# identical either way.
import importlib.util as _iu
_spec = _iu.spec_from_file_location(
    "stage_runtime_truth_lane",
    os.path.join(ROOT, "scripts", "stages", "stage_runtime_truth.py"),
)
_mod = _iu.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
result = _mod.stage_runtime_truth(Args())
tracer.uninstall()
recorder.close()

rt_ev = [e for e in result["actual_evidence"] if e["stage_name"] == "stage_runtime_truth"]
print("RESULT_JSON:" + json.dumps({
    "events": result["trace_source"]["events"],
    "stages_traced": result["trace_source"]["stages_traced"],
    "rt_traced": bool(rt_ev and rt_ev[0]["traced"]),
    "rt_in_flight": rt_ev[0]["in_flight"] if rt_ev else -1,
    "trace_file_exists": os.path.exists(os.path.join(BUILD_DIR, "runtime_truth_trace.jsonl")),
}))
'''
        env = dict(os.environ)
        env["NX_BUILD_DIR"] = build_dir
        proc = subprocess.run(
            [sys.executable, "-c", driver],
            cwd=os.path.join(os.path.dirname(__file__), ".."),
            capture_output=True, text=True, timeout=120, env=env,
        )
        assert proc.returncode == 0, f"production lane driver failed:\n{proc.stderr[-2000:]}"
        marker = [l for l in proc.stdout.splitlines() if l.startswith("RESULT_JSON:")]
        assert marker, f"no result line in output:\n{proc.stdout[-2000:]}\n{proc.stderr[-1000:]}"
        outcome = json.loads(marker[0][len("RESULT_JSON:"):])
        assert outcome["trace_file_exists"], "the trace artifact must be emitted by the run"
        assert outcome["events"] > 0, "the real stage execution must emit truth events"
        assert outcome["stages_traced"] >= 1
        assert outcome["rt_traced"] is True, \
            "the analyzing stage's own execution must appear in the trace"
        assert outcome["rt_in_flight"] == 1, \
            "the analyzing stage is mid-flight when it reads the trace -- " \
            "entered but not yet exited, honestly not unwound"


class TestStageIntegration:
    def test_stage_module_importable(self):
        import importlib.util as iu
        spec = iu.spec_from_file_location(
            "stage_runtime_truth",
            "scripts/stages/stage_runtime_truth.py",
        )
        mod = iu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert hasattr(mod, "stage_runtime_truth")
        assert callable(mod.stage_runtime_truth)

    def test_stage_passes_trace_path_to_monitor(self):
        """Wiring: the production stage consumes the emitted trace artifact."""
        src = open("scripts/stages/stage_runtime_truth.py", encoding="utf-8").read()
        assert "runtime_truth_trace.jsonl" in src
        assert "trace_path" in src

    def test_build_installs_tracer_when_enabled(self):
        """Wiring: the pipeline installs runtime tracing when the runtime-truth
        verification lane is enabled, so real stage executions emit the events."""
        src = open("scripts/build.py", encoding="utf-8").read()
        assert "StageTracer" in src
        assert "runtime_truth_trace.jsonl" in src
        assert ".install()" in src


def test_la854_dead_helper_attribute_and_shadowed_calls_not_intended(tmp_path):
    # Synthetic build: only the live main() pipeline call is intent.  Dead
    # branches, test helpers, attribute lookalikes, and local shadows are not.
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "build.py").write_text(
        "from scripts.stages import stage_live\n"
        "def main():\n"
        "    stage_live(opts)\n"
        "    if False:\n"
        "        stage_dead(opts)\n"
        "def test_helper():\n"
        "    stage_test(opts)\n"
        "def helper():\n"
        "    stage_nested(opts)\n"
        "obj.stage_attr(opts)\n"
        "stage_shadow = lambda opts: True\n"
        "stage_shadow(opts)\n"
    )
    (scripts / "stages").mkdir()
    (scripts / "stages" / "stage_live.py").write_text("def stage_live(opts):\n    return True\n")
    monitor = RuntimeTruthMonitor(str(scripts))
    intents = monitor._parse_intended_execution()
    assert [i.stage_name for i in intents] == ["stage_live"]
