"""
runtime_truth/monitor.py

Purpose:
Monitors "runtime truth" — the gap between what the build pipeline intends to
execute (stage calls in build.py) and what actually happened at runtime.
Produces a truth score.

Evidence model (LA-1444):
The actual evidence is EXECUTED-STAGE runtime trace evidence.  Stages run
under sys.settrace instrumentation (StageTracer) which emits runtime-truth
events as they execute: stage_entered, assertion_evaluated, validation_fired,
exception_raised, stage_exited.  Those emitted events — streamed to memory or
to a JSONL trace artifact during a traced pipeline run — are the only
affirmative runtime evidence.

Static source shape (assertion counts, validation keywords, function
definitions) is never affirmative evidence here.  It serves exactly one
supporting role: the site map that interprets the runtime trace — when line
N of a stage module executes, the map is what tells us line N is inside an
assertion.  A stage whose source is full of assertions but which never
executes therefore scores zero truth; a stage that exits before its
assertions is measurably vacuous.  Both were invisible to the pre-LA-1444
static-scan model.

Architectural Role:
Consumed by the release confidence scorer (F197) and the self-critique
engine (F200) to quantify execution integrity.

Security Relevance:
If intended execution paths lack runtime evidence, the pipeline may produce
false confidence.  The truth score measures how well intent matches
observed, traced reality.
"""
from __future__ import annotations

import ast
import json
import os
import sys
import time
from dataclasses import dataclass, field
from typing import Any

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)


@dataclass
class IntendedExecution:
    """
    IntendedExecution

    Purpose:
    Captures an intended stage execution — the stage function call as declared
    in build.py, including its line number and optional flag gating.  This is
    the PLAN side of runtime truth and is legitimately static: intent exists
    before and independent of any particular run.

    Lifecycle:
    Created during _parse_intended_execution().
    """
    stage_name: str
    line_number: int
    call_expression: str
    enabled_by_flag: str | None = None


@dataclass
class RuntimeTruthEvent:
    """
    RuntimeTruthEvent

    Purpose:
    One emitted runtime-truth event from a traced stage execution.  Events
    are the evidence atoms of the LA-1444 model: they exist only because a
    stage genuinely executed under instrumentation.  An execution without
    the tracer emits nothing at all.

    Event types:
    - stage_entered        the stage function frame was entered
    - assertion_evaluated  execution reached an assertion site
    - validation_fired     execution reached a validation construct
                           (raise / sys.exit / return-False / error-log)
    - exception_raised     an exception was set in a traced frame
    - stage_exited         the stage function frame returned or unwound,
                           carrying aggregated execution totals
    """
    event_type: str
    stage_name: str
    module_path: str
    sequence: int
    timestamp: float
    detail: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "event": self.event_type,
            "stage": self.stage_name,
            "module": self.module_path,
            "seq": self.sequence,
            "ts": self.timestamp,
            "detail": self.detail,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "RuntimeTruthEvent":
        return cls(
            event_type=d["event"],
            stage_name=d["stage"],
            module_path=d.get("module", ""),
            sequence=d.get("seq", 0),
            timestamp=d.get("ts", 0.0),
            detail=d.get("detail", {}) or {},
        )


@dataclass
class ActualEvidence:
    """
    ActualEvidence

    Purpose:
    Runtime-derived evidence for one intended stage, aggregated purely from
    emitted trace events.  Every counter here is a runtime measurement:
    assertions_executed counts assertion sites execution actually reached,
    not assertion statements present in the source.  When no trace events
    exist for the stage every field is zero/false regardless of what the
    source contains — that is the LA-1444 invariant.

    Lifecycle:
    Created during _runtime_evidence_from_events().
    """
    stage_name: str
    traced: bool
    invocations: int = 0
    completed: bool = False
    in_flight: int = 0
    lines_executed: int = 0
    assertion_sites_total: int = 0
    assertions_executed: int = 0
    validation_sites_total: int = 0
    validations_executed: int = 0
    assertion_failures: int = 0
    validation_events: int = 0
    evidence_kind: str = "none -- no runtime trace events"


@dataclass
class GapAnalysis:
    """
    GapAnalysis

    Purpose:
    Describes a gap between intended execution and observed runtime evidence —
    a stage never traced, an unwinding stage, a failing assertion, or vacuous
    validation (validation sites exist but none executed).

    Lifecycle:
    Created during _compute_gaps().
    """
    stage_name: str
    intended: bool
    has_evidence: bool
    gap_type: str
    description: str


class TruthTraceRecorder:
    """
    TruthTraceRecorder

    Purpose:
    Collects emitted runtime truth events in memory and optionally streams
    them to a JSONL trace artifact.  The artifact lane is what decouples
    emission from analysis: a pipeline run with tracing enabled writes the
    trace incrementally, and the monitor analyzes the emitted events later —
    including after the process exits.

    Lifecycle:
    Created by a tracer or by execute_stage_traced(); close() flushes the
    stream.  load_events() reads a JSONL artifact back into event dicts.
    """

    def __init__(self, trace_path: str | None = None):
        self._events: list[RuntimeTruthEvent] = []
        self._seq = 0
        self._trace_path = trace_path
        self._stream = None
        if trace_path:
            os.makedirs(os.path.dirname(os.path.abspath(trace_path)), exist_ok=True)
            # Write mode, deliberately: a trace artifact is the evidence of
            # ONE traced run.  Append mode would contaminate the analysis
            # with events from earlier unrelated executions.
            self._stream = open(trace_path, "w", encoding="utf-8")

    @property
    def events(self) -> list[RuntimeTruthEvent]:
        return list(self._events)

    def record(self, event_type: str, stage_name: str, module_path: str, **detail) -> RuntimeTruthEvent:
        self._seq += 1
        ev = RuntimeTruthEvent(
            event_type=event_type,
            stage_name=stage_name,
            module_path=module_path,
            sequence=self._seq,
            timestamp=time.time(),
            detail=dict(detail),
        )
        self._events.append(ev)
        if self._stream is not None:
            try:
                self._stream.write(json.dumps(ev.to_dict()) + "\n")
                self._stream.flush()
            except (OSError, ValueError):
                # A stream failure must never corrupt the traced process;
                # in-memory events still carry the evidence.
                pass
        return ev

    def close(self):
        if self._stream is not None:
            try:
                self._stream.close()
            finally:
                self._stream = None

    @staticmethod
    def load_events(trace_path: str) -> list[dict]:
        """Load a JSONL trace artifact as event dicts (tolerant of truncation)."""
        rows: list[dict] = []
        if not trace_path or not os.path.exists(trace_path):
            return rows
        try:
            with open(trace_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue  # truncated final line after a hard crash
                    if isinstance(row, dict) and "event" in row:
                        rows.append(row)
        except OSError:
            return []
        return rows


def scan_validation_sites(module_path: str) -> dict:
    """
    scan_validation_sites

    Purpose:
    Build the static SITE MAP for one stage module: which lines belong to
    assertion sites and which to validation constructs.  This map is the
    interpretation layer of the runtime trace, never evidence in itself —
    it answers "when line N executed, what kind of site was that?" and
    provides the denominators for vacuity measurement.

    Validation constructs are AST-verified (LA-853): real raise / sys.exit /
    return-False / error-log nodes in the execution structure — never regex
    matches over comments, docstrings, or string literals.

    Outputs:
    Dict with by_line (lineno -> (kind, site_id)), assertion_sites,
    validation_sites.
    """
    empty = {"by_line": {}, "assertion_sites": [], "validation_sites": []}
    try:
        with open(module_path, encoding="utf-8") as f:
            source = f.read()
        tree = ast.parse(source, filename=module_path)
    except (SyntaxError, OSError):
        return empty

    by_line: dict[int, tuple[str, str]] = {}
    assertion_sites: list[str] = []
    validation_sites: list[str] = []

    def _span_lines(node) -> range:
        end = getattr(node, "end_lineno", None) or node.lineno
        return range(node.lineno, end + 1)

    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            site = f"assert@{node.lineno}"
            assertion_sites.append(site)
            for ln in _span_lines(node):
                by_line.setdefault(ln, ("assertion", site))
        elif isinstance(node, ast.Raise):
            site = f"raise@{node.lineno}"
            validation_sites.append(site)
            for ln in _span_lines(node):
                by_line.setdefault(ln, ("raise", site))
        elif isinstance(node, ast.Return):
            if isinstance(node.value, ast.Constant) and node.value.value is False:
                site = f"return-false@{node.lineno}"
                validation_sites.append(site)
                for ln in _span_lines(node):
                    by_line.setdefault(ln, ("return-false", site))
        elif isinstance(node, ast.Call):
            vfunc = node.func
            vparts: list[str] = []
            while isinstance(vfunc, ast.Attribute):
                vparts.append(vfunc.attr)
                vfunc = vfunc.value
            if isinstance(vfunc, ast.Name):
                vparts.append(vfunc.id)
            vdotted = ".".join(reversed(vparts))
            kind = None
            if vdotted == "sys.exit":
                kind = "sys.exit"
            elif vdotted.endswith((".error", ".warning", ".critical")):
                kind = "error-log"
            if kind:
                site = f"{kind}@{node.lineno}"
                validation_sites.append(site)
                for ln in _span_lines(node):
                    by_line.setdefault(ln, (kind, site))

    return {
        "by_line": by_line,
        "assertion_sites": sorted(set(assertion_sites)),
        "validation_sites": sorted(set(validation_sites)),
    }


class StageTracer:
    """
    StageTracer

    Purpose:
    sys.settrace-based runtime instrumentation for pipeline stages.  While
    installed, frames belonging to stage modules are line-traced; the tracer
    emits runtime truth events into the recorder as execution happens.

    Tracing scope: frames whose module file is in module_paths, or whose
    module file is a stage*.py inside one of stage_dirs.  Functions whose
    names start with "stage" open invocations; helper frames in the same
    modules credit the enclosing invocation, so validation logic factored
    into module-local helpers is still measured.

    Scope limits (honest): tracing covers the current thread only
    (sys.settrace); code outside stage modules is observed for neither lines
    nor validation sites.  Unwinding outcome uses the frame event stream: an
    entry frame whose last event before 'return' is 'exception' unwound.

    Non-interference contract: any internal failure disables the tracer
    rather than corrupting the traced process, and uninstall() restores the
    previously installed trace function instead of clobbering it.
    """

    def __init__(self, recorder: TruthTraceRecorder,
                 module_paths=None, stage_dirs=None):
        self._recorder = recorder
        self._module_paths = {os.path.abspath(p) for p in (module_paths or ())}
        self._stage_dirs = tuple(os.path.abspath(d) for d in (stage_dirs or ()))
        self._invocations: list[dict] = []
        self._site_cache: dict[str, dict] = {}
        self._file_cache: dict[str, bool] = {}
        self._installed = False
        self._previous_trace = None
        self._failed = False
        # Pre-bound trace functions.  A bound method is a NEW object on every
        # attribute access, so `sys.gettrace() is self._global_trace` would
        # never be true and uninstall() would silently never restore -- the
        # tracer would stay installed for the rest of the process.  Binding
        # once here makes the identity comparison sound.
        self._global_trace_fn = self._global_trace
        self._local_trace_fn = self._local_trace

    # -- installation ------------------------------------------------------

    def install(self):
        if self._installed:
            return
        self._previous_trace = sys.gettrace()
        sys.settrace(self._global_trace_fn)
        self._installed = True

    def uninstall(self):
        if not self._installed:
            return
        # Restore, do not clobber: if another tracer (coverage, debugger) was
        # active before us it comes back; if someone swapped tracing after us
        # we leave their state alone.
        if sys.gettrace() is self._global_trace_fn:
            sys.settrace(self._previous_trace)
        self._installed = False

    def __enter__(self):
        self.install()
        return self

    def __exit__(self, *exc):
        self.uninstall()
        return False

    def _disable(self):
        self._failed = True
        try:
            if sys.gettrace() is self._global_trace_fn:
                sys.settrace(self._previous_trace)
        except Exception:
            pass
        self._installed = False

    # -- frame classification ----------------------------------------------

    def _is_traced_module(self, filename: str) -> bool:
        if not filename:
            return False
        cached = self._file_cache.get(filename)
        if cached is not None:
            return cached
        decision = False
        ap = os.path.abspath(filename)
        if ap in self._module_paths:
            decision = True
        else:
            base = os.path.basename(ap)
            if base.startswith("stage") and base.endswith(".py") and self._stage_dirs:
                d = os.path.dirname(ap)
                for sdir in self._stage_dirs:
                    if d == sdir or d.startswith(sdir + os.sep):
                        decision = True
                        break
        self._file_cache[filename] = decision
        return decision

    def _sites_for(self, filename: str) -> dict:
        sites = self._site_cache.get(filename)
        if sites is None:
            sites = scan_validation_sites(filename)
            self._site_cache[filename] = sites
        return sites

    # -- trace functions ----------------------------------------------------

    def _global_trace(self, frame, event, arg):
        try:
            if event == "call" and self._is_traced_module(frame.f_code.co_filename):
                if frame.f_code.co_name.startswith("stage"):
                    self._begin_invocation(frame)
                return self._local_trace_fn
        except Exception:
            self._disable()
        return None

    def _begin_invocation(self, frame):
        module = frame.f_code.co_filename
        stage = frame.f_code.co_name
        inv = {
            "frame": frame,
            "stage": stage,
            "module": module,
            "start": time.perf_counter(),
            "lines": set(),
            "assertions_hit": set(),
            "validations_hit": set(),
            "exceptions": [],
            "entry_last_event": "call",
            "entry_last_exception": None,
        }
        self._invocations.append(inv)
        self._recorder.record("stage_entered", stage, module)

    def _local_trace(self, frame, event, arg):
        try:
            if not self._invocations:
                return self._local_trace_fn
            inv = self._invocations[-1]
            is_entry = frame is inv["frame"]
            if event == "line":
                inv["lines"].add(frame.f_lineno)
                if is_entry:
                    inv["entry_last_event"] = "line"
                sites = self._sites_for(frame.f_code.co_filename)
                hit = sites["by_line"].get(frame.f_lineno)
                if hit:
                    kind, site = hit
                    if kind == "assertion":
                        if site not in inv["assertions_hit"]:
                            inv["assertions_hit"].add(site)
                            self._recorder.record(
                                "assertion_evaluated", inv["stage"],
                                frame.f_code.co_filename, site=site,
                                line=frame.f_lineno)
                    else:
                        if site not in inv["validations_hit"]:
                            inv["validations_hit"].add(site)
                            self._recorder.record(
                                "validation_fired", inv["stage"],
                                frame.f_code.co_filename, site=site,
                                line=frame.f_lineno, kind=kind)
            elif event == "exception":
                exc_type = arg[0].__name__ if arg and arg[0] is not None else "unknown"
                inv["exceptions"].append({"type": exc_type, "line": frame.f_lineno})
                if is_entry:
                    inv["entry_last_event"] = "exception"
                    inv["entry_last_exception"] = exc_type
                self._recorder.record(
                    "exception_raised", inv["stage"], frame.f_code.co_filename,
                    line=frame.f_lineno, exception_type=exc_type)
            elif event == "return" and is_entry:
                self._finish_invocation(inv)
        except Exception:
            self._disable()
        return self._local_trace_fn if not self._failed else None

    def _finish_invocation(self, inv):
        module = inv["module"]
        sites = self._sites_for(module)
        unwound = inv["entry_last_event"] == "exception"
        duration = time.perf_counter() - inv["start"]
        # Distinct exception types seen, in order of first appearance.
        exc_types = list(dict.fromkeys(e["type"] for e in inv["exceptions"]))
        self._recorder.record(
            "stage_exited", inv["stage"], module,
            outcome="raised" if unwound else "returned",
            unwind_exception=inv["entry_last_exception"] if unwound else None,
            lines_executed=len(inv["lines"]),
            assertion_sites_total=len(sites["assertion_sites"]),
            assertion_sites_executed=len(inv["assertions_hit"]),
            validation_sites_total=len(sites["validation_sites"]),
            validation_sites_executed=len(inv["validations_hit"]),
            exception_types=exc_types,
            duration_s=round(duration, 6),
        )
        if self._invocations and self._invocations[-1] is inv:
            self._invocations.pop()
        elif inv in self._invocations:
            self._invocations.remove(inv)


class RuntimeTruthMonitor:
    """
    RuntimeTruthMonitor

    Purpose:
    Compares intended pipeline execution (stage calls from build.py — the
    plan) against executed runtime evidence (emitted trace events) to produce
    a truth score.  Also provides the tracing machinery itself:
    execute_stage_traced() runs one stage callable under instrumentation, and
    StageTracer supports the pipeline-wide verification lane.

    Lifecycle:
    Created on demand; record_runtime_truth() drives the analysis.
    """

    def __init__(self, scripts_dir: str | None = None):
        # scripts/runtime_truth/monitor.py -> two dirnames up is the scripts/
        # directory itself. (The previous code appended another "scripts"
        # component, producing the nonexistent scripts/scripts and silently
        # emptying every scan that relied on the default.)
        self.scripts_dir = scripts_dir or os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))
        )

    # ------------------------------------------------------------------
    # Traced execution API
    # ------------------------------------------------------------------

    def execute_stage_traced(self, stage_callable, *args, recorder=None, **kwargs) -> dict:
        """
        execute_stage_traced

        Purpose:
        Execute one pipeline stage callable under runtime truth tracing and
        return the execution record: outcome, result/exception, and the
        runtime truth events emitted during the run.  This is genuine
        execution — the stage really runs, with its real inputs — and the
        events exist only because it ran under instrumentation.

        Exceptions raised by the stage are captured, not re-raised: a
        failing stage is runtime evidence, and this API exists to observe
        exactly that.  The authoritative outcome comes from this wrapper;
        the tracer's own stage_exited event independently records what the
        frame stream observed.
        """
        rec = recorder or TruthTraceRecorder()
        before = len(rec.events)
        module_file = os.path.abspath(stage_callable.__code__.co_filename)
        tracer = StageTracer(rec, module_paths={module_file})
        outcome, exc, result = "returned", None, None
        tracer.install()
        try:
            result = stage_callable(*args, **kwargs)
        except BaseException as e:  # evidence, not failure of this API
            outcome, exc = "raised", e
        finally:
            tracer.uninstall()
        emitted = rec.events[before:]
        return {
            "stage_name": getattr(stage_callable, "__name__", "?"),
            "module_path": module_file,
            "outcome": outcome,
            "exception": exc,
            "result": result,
            "events": [e.to_dict() for e in emitted],
            "recorder": rec,
        }

    # ------------------------------------------------------------------
    # Analysis
    # ------------------------------------------------------------------

    def record_runtime_truth(self, build_dir: str | None = None,
                             trace_events=None, trace_path: str | None = None) -> dict[str, Any]:
        """
        record_runtime_truth

        Purpose:
        Main entry point — parses intended execution, derives actual evidence
        from emitted runtime trace events, computes gaps, and produces a
        truth score.

        Inputs:
        build_dir — build directory whose artifacts are executed for
        genuine runtime observation (LA-850 artifact lane)
        trace_events — emitted runtime truth events (dicts or
        RuntimeTruthEvent) from a traced run
        trace_path — JSONL trace artifact written by a traced run; the
        production lane streams build/runtime_truth_trace.jsonl

        Without trace input the honest answer is zero truth: no execution
        was observed, and static source shape cannot substitute for it.

        Outputs:
        Dict with intended_execution, actual_evidence, gaps, truth_score.
        """
        intended = self._parse_intended_execution()
        events = self._collect_events(trace_events, trace_path)
        actual = self._runtime_evidence_from_events(intended, events)
        gaps = self._compute_gaps(intended, actual)
        truth_score = self._compute_truth_score(intended, actual, gaps)
        # LA-850: genuine runtime observation of build artifacts -- a
        # separate artifact-level lane, distinct from stage tracing.
        runtime_obs = self._observe_runtime_evidence(build_dir) if build_dir else {
            "observation_kind": "subprocess execution",
            "observed": False,
            "reason": "no build_dir supplied",
            "artifacts": [],
        }

        traced_count = sum(1 for a in actual if a.traced)
        return {
            # Evidence-kind honesty: the plan is static, the evidence is
            # executed runtime traces or it is nothing.
            "evidence_kinds": {
                "intended_execution": "static plan parse -- the intent, not evidence",
                "actual_evidence": "executed runtime trace events -- or absent",
                "runtime_observation": runtime_obs.get("observation_kind"),
            },
            "trace_source": {
                "path": trace_path,
                "events": len(events),
                "in_memory": trace_events is not None,
                "stages_traced": traced_count,
            },
            "runtime_observation": runtime_obs,
            "intended_execution": [
                {
                    "stage_name": i.stage_name,
                    "line_number": i.line_number,
                    "call_expression": i.call_expression,
                    "enabled_by_flag": i.enabled_by_flag,
                }
                for i in intended
            ],
            "actual_evidence": [
                {
                    "stage_name": a.stage_name,
                    "traced": a.traced,
                    "invocations": a.invocations,
                    "completed": a.completed,
                    "in_flight": a.in_flight,
                    "lines_executed": a.lines_executed,
                    "assertion_sites_total": a.assertion_sites_total,
                    "assertions_executed": a.assertions_executed,
                    "validation_sites_total": a.validation_sites_total,
                    "validations_executed": a.validations_executed,
                    "assertion_failures": a.assertion_failures,
                    "validation_events": a.validation_events,
                    "evidence_kind": a.evidence_kind,
                }
                for a in actual
            ],
            "gaps": [
                {
                    "stage_name": g.stage_name,
                    "intended": g.intended,
                    "has_evidence": g.has_evidence,
                    "gap_type": g.gap_type,
                    "description": g.description,
                }
                for g in gaps
            ],
            "truth_score": truth_score,
        }

    def _collect_events(self, trace_events, trace_path) -> list[dict]:
        """Normalize event input: in-memory events and/or a JSONL artifact."""
        rows: list[dict] = []
        if trace_events:
            for ev in trace_events:
                if isinstance(ev, RuntimeTruthEvent):
                    rows.append(ev.to_dict())
                elif isinstance(ev, dict) and "event" in ev:
                    rows.append(ev)
        if trace_path:
            rows.extend(TruthTraceRecorder.load_events(trace_path))
        return rows

    def _parse_intended_execution(self) -> list[IntendedExecution]:
        """
        _parse_intended_execution

        Purpose:
        Parses build.py to extract stage_* function calls and the CLI flag
        that gates each one.  This is the PLAN: what the pipeline intends to
        execute.  Intent is legitimately static — it exists independent of
        any particular run — but it is never presented as evidence of what
        actually happened.

        Method:

        1. Every ast.Call node in build.py is examined, not only bare
           expression statements — real call sites are predominantly nested
           inside `if not stage_x(opts):` tests and assignments.
        2. Enablement is derived from the actual guard structure: walking up
           the parent chain, the nearest enclosing If whose test references
           opts.<flag>/args.<flag> — with the call site inside the If body,
           not inside the test itself — is the controlling flag.
        """
        build_path = os.path.join(self.scripts_dir, "build.py")
        intended: list[IntendedExecution] = []
        if not os.path.exists(build_path):
            return intended

        try:
            with open(build_path, encoding="utf-8") as f:
                source = f.read()
            tree = ast.parse(source, filename=build_path)
        except (SyntaxError, OSError):
            return intended

        # Note: there is deliberately no stage-module scan here.  Call-site
        # detection is purely syntactic — anything called as stage_* in
        # build.py is an intended execution, even when no module implements
        # it, because that absence is exactly what the missing_stage_file
        # gap exists to report.  The implementing-module scan lives in
        # _stage_module_map() and runs only for gap diagnosis.

        # 1. Parent map for guard-chain analysis.
        parent: dict[int, ast.AST] = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parent[id(child)] = node

        def _flags_in_test(test: ast.AST) -> list[str]:
            flags: list[str] = []
            for n in ast.walk(test):
                if (isinstance(n, ast.Attribute)
                        and isinstance(n.value, ast.Name)
                        and n.value.id in ("opts", "args")):
                    flags.append(n.attr)
            return flags

        def _controlling_flag(call_node: ast.AST) -> str | None:
            node = call_node
            while id(node) in parent:
                p = parent[id(node)]
                if isinstance(p, ast.If):
                    # The guard must CONTROL the call: the call has to be in
                    # the body/orelse. A call inside the test itself (e.g.
                    # `if not stage_x(opts):`) is not gated by that If.
                    in_test = any(n is node for n in ast.walk(p.test))
                    if not in_test:
                        flags = _flags_in_test(p.test)
                        if flags:
                            return flags[0]
                node = p
            return None

        # LA-854: intent is not every syntactic stage-shaped call.  Resolve
        # the call spelling against stage imports, reject locally shadowed
        # names, and exclude structurally dead/test/helper code.  Bare
        # unresolved names in the pipeline entry function are retained so a
        # genuinely missing implementation remains visible as
        # missing_stage_file evidence rather than disappearing silently.
        imported_stage_names: set[str] = set()
        imported_stage_modules: set[str] = set()
        shadowed_stage_names: set[str] = set()
        for top in tree.body:
            if isinstance(top, ast.ImportFrom):
                if top.module == "scripts.stages":
                    for al in top.names:
                        bound = al.asname or al.name
                        if bound.startswith("stage"):
                            imported_stage_names.add(bound)
                        if al.name.startswith("stage"):
                            imported_stage_modules.add(al.name)
                elif top.module and top.module.startswith("scripts.stages.stage"):
                    for al in top.names:
                        bound = al.asname or al.name
                        if bound.startswith("stage"):
                            imported_stage_names.add(bound)
            elif isinstance(top, (ast.Assign, ast.AnnAssign, ast.FunctionDef,
                                  ast.AsyncFunctionDef, ast.ClassDef)):
                names = []
                if isinstance(top, ast.Assign):
                    names = [t.id for t in top.targets if isinstance(t, ast.Name)]
                elif isinstance(top, ast.AnnAssign) and isinstance(top.target, ast.Name):
                    names = [top.target.id]
                elif isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names = [top.name]
                for name in names:
                    if name.startswith("stage") and name not in imported_stage_names:
                        shadowed_stage_names.add(name)

        def _inside(node, root):
            return any(n is node for n in ast.walk(root))

        def _dead_branch(node):
            cur = node
            while id(cur) in parent:
                p = parent[id(cur)]
                if isinstance(p, ast.If):
                    test = p.test
                    false_lit = (isinstance(test, ast.Constant)
                                 and test.value in (False, 0, None))
                    true_lit = (isinstance(test, ast.Constant)
                                and test.value is True)
                    if false_lit and _inside(cur, ast.Module(body=p.body, type_ignores=[])):
                        return True
                    if true_lit and p.orelse and _inside(cur, ast.Module(body=p.orelse, type_ignores=[])):
                        return True
                cur = p
            return False

        def _enclosing_functions(node):
            out = []
            cur = node
            while id(cur) in parent:
                cur = parent[id(cur)]
                if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    out.append(cur.name)
            return out

        def _resolved_stage_candidate(node, fname, is_attribute, base_name):
            if fname in shadowed_stage_names:
                return False
            if _dead_branch(node):
                return False
            funcs = _enclosing_functions(node)
            if funcs:
                # Nested helper/test definitions are not pipeline intent.
                # The real orchestrator entry is main(); module-top-level
                # calls in small fixtures remain valid.
                if any(f != "main" for f in funcs) or funcs[-1] != "main":
                    return False
            if is_attribute:
                return base_name in imported_stage_modules
            # Direct calls in build.py are normally bound by the scripts.stages
            # import block.  In minimal synthetic fixtures there may be no
            # import block; retain those as unresolved intent so the
            # missing-stage-file diagnosis can fire.
            if imported_stage_names:
                return fname in imported_stage_names
            return True

        seen: set[tuple[str, int]] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            fname = None
            for cand in (
                func.id if isinstance(func, ast.Name) else None,
                func.attr if isinstance(func, ast.Attribute) else None,
            ):
                if cand is None:
                    continue
                # Syntactic detection: anything called as stage_* in build.py
                # is an intended execution — even when no stage module defines
                # it, because that absence is exactly what the
                # missing_stage_file gap exists to report.
                if cand.startswith("stage"):
                    fname = cand
                    break
            if fname is None:
                continue
            if not _resolved_stage_candidate(
                    node, fname, isinstance(func, ast.Attribute),
                    func.value.id if isinstance(func, ast.Attribute)
                    and isinstance(func.value, ast.Name) else None):
                continue
            key = (fname, node.lineno)
            if key in seen:
                continue
            seen.add(key)
            intended.append(IntendedExecution(
                stage_name=fname,
                line_number=node.lineno,
                call_expression=f"{fname}(...)",
                enabled_by_flag=_controlling_flag(node),
            ))

        intended.sort(key=lambda i: i.line_number)
        return intended

    def _observe_runtime_evidence(self, build_dir: str) -> dict[str, Any]:
        """Execute observable build artifacts and record real runtime evidence.

        LA-850: runtime truth requires runtime observation.  This executes
        artifact entry points with a bounded timeout and records exit
        status, output presence, and duration -- the artifact-level lane,
        distinct from the stage-tracing lane.
        """
        observations: list[dict[str, Any]] = []
        if not build_dir or not os.path.isdir(build_dir):
            return {"observation_kind": "subprocess execution",
                    "observed": False,
                    "reason": "build directory absent",
                    "artifacts": []}
        import subprocess
        import time as _time
        candidates = []
        for fname in sorted(os.listdir(build_dir))[:40]:
            fpath = os.path.join(build_dir, fname)
            if not os.path.isfile(fpath):
                continue
            if fname.endswith(".py"):
                candidates.append((fpath, [sys.executable, fpath]))
            elif os.access(fpath, os.X_OK) and not fname.endswith((".json", ".md", ".txt")):
                candidates.append((fpath, [fpath]))
        for fpath, argv in candidates[:6]:
            start = _time.time()
            try:
                proc = subprocess.run(
                    argv, capture_output=True, timeout=10,
                    cwd=build_dir,
                )
                observations.append({
                    "artifact": os.path.basename(fpath),
                    "exit_code": proc.returncode,
                    "stdout_bytes": len(proc.stdout),
                    "stderr_bytes": len(proc.stderr),
                    "duration_s": round(_time.time() - start, 3),
                    "executed": True,
                })
            except subprocess.TimeoutExpired:
                observations.append({
                    "artifact": os.path.basename(fpath),
                    "executed": False, "reason": "timeout",
                })
            except (OSError, PermissionError) as exc:
                observations.append({
                    "artifact": os.path.basename(fpath),
                    "executed": False, "reason": f"{type(exc).__name__}",
                })
        return {"observation_kind": "subprocess execution",
                "observed": bool(observations),
                "artifacts": observations}

    def _stage_module_map(self) -> dict[str, str]:
        """Map stage-function names to implementing module files.  Static
        intent-side diagnosis only: used to distinguish 'never executed'
        from 'cannot execute — no such module'."""
        stages_dir = os.path.join(self.scripts_dir, "stages")
        mapping: dict[str, str] = {}
        if not os.path.isdir(stages_dir):
            return mapping
        for fname in os.listdir(stages_dir):
            if not (fname.startswith("stage") and fname.endswith(".py")):
                continue
            fpath = os.path.join(stages_dir, fname)
            try:
                with open(fpath, encoding="utf-8") as f:
                    ftree = ast.parse(f.read(), filename=fpath)
                for fnode in ftree.body:
                    if isinstance(fnode, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        mapping.setdefault(fnode.name, fpath)
            except (SyntaxError, OSError):
                continue
        return mapping

    def _runtime_evidence_from_events(
        self, intended: list[IntendedExecution], events: list[dict]
    ) -> list[ActualEvidence]:
        """
        _runtime_evidence_from_events

        Purpose:
        Derive per-stage runtime evidence purely from emitted trace events.
        No events for a stage means no evidence — regardless of what the
        stage's source contains.  Static shape appears only inside the
        tracer-emitted site totals, where it interprets what executed.
        """
        by_stage: dict[str, list[dict]] = {}
        for ev in events:
            stage = ev.get("stage")
            if stage:
                by_stage.setdefault(stage, []).append(ev)

        evidence: list[ActualEvidence] = []
        for intent in intended:
            sevents = by_stage.get(intent.stage_name, [])
            entered = [e for e in sevents if e.get("event") == "stage_entered"]
            if not entered:
                evidence.append(ActualEvidence(
                    stage_name=intent.stage_name,
                    traced=False,
                    evidence_kind="none -- no runtime trace events",
                ))
                continue

            exited = [e for e in sevents if e.get("event") == "stage_exited"]
            assertion_hits = [e for e in sevents if e.get("event") == "assertion_evaluated"]
            validation_hits = [e for e in sevents if e.get("event") == "validation_fired"]
            details = [e.get("detail", {}) or {} for e in exited]

            completed = any(d.get("outcome") == "returned" for d in details)
            # Entered without a matching exit is IN FLIGHT (still executing
            # -- e.g. the analyzing stage itself when the trace is read
            # mid-run), not unwound: unwinding is only what the exit stream
            # explicitly recorded.
            in_flight = max(0, len(entered) - len(exited))
            # An assertion failure is any invocation in which an
            # AssertionError was OBSERVED at runtime -- whether it unwound
            # the stage or the stage caught and tolerated it.  Counting only
            # unwinding failures would launder failing assertions hidden by
            # internal try/except into validation passes.  The per-invocation
            # exception_types stream records both kinds.
            assertion_failures = sum(
                1 for d in details
                if "AssertionError" in (d.get("exception_types") or [])
                or (d.get("outcome") == "raised" and d.get("unwind_exception") == "AssertionError")
            )
            # Per-invocation numbers are aggregated conservatively: the best
            # single invocation carries the strongest evidence.
            lines_executed = max((d.get("lines_executed", 0) for d in details), default=0)
            sites_total = max((d.get("assertion_sites_total", 0) for d in details), default=0)
            sites_exec = max((d.get("assertion_sites_executed", 0) for d in details), default=0)
            vals_total = max((d.get("validation_sites_total", 0) for d in details), default=0)
            vals_exec = max((d.get("validation_sites_executed", 0) for d in details), default=0)
            evidence.append(ActualEvidence(
                stage_name=intent.stage_name,
                traced=True,
                invocations=len(entered),
                completed=completed,
                in_flight=in_flight,
                lines_executed=lines_executed,
                assertion_sites_total=sites_total,
                assertions_executed=max(sites_exec, len({e.get("detail", {}).get("site") for e in assertion_hits}) if assertion_hits else sites_exec),
                validation_sites_total=vals_total,
                validations_executed=max(vals_exec, len({e.get("detail", {}).get("site") for e in validation_hits}) if validation_hits else vals_exec),
                assertion_failures=assertion_failures,
                validation_events=len(validation_hits),
                evidence_kind="executed runtime trace",
            ))
        return evidence

    def _compute_gaps(
        self,
        intended: list[IntendedExecution],
        actual: list[ActualEvidence],
    ) -> list[GapAnalysis]:
        """
        _compute_gaps

        Purpose:
        Compares intended execution against observed runtime evidence:
        missing stage modules (static intent consistency), stages never
        traced, unwinding stages, failing assertions, and vacuous validation
        — validation sites exist but the execution never reached them.
        """
        gaps: list[GapAnalysis] = []
        actual_map = {a.stage_name: a for a in actual}
        module_map = self._stage_module_map()

        for intent in intended:
            ev = actual_map.get(intent.stage_name)
            if ev is None or not ev.traced:
                if intent.stage_name not in module_map:
                    gaps.append(GapAnalysis(
                        stage_name=intent.stage_name,
                        intended=True,
                        has_evidence=False,
                        gap_type="missing_stage_file",
                        description=f"Stage {intent.stage_name} has no implementing module — it cannot execute at all",
                    ))
                else:
                    gaps.append(GapAnalysis(
                        stage_name=intent.stage_name,
                        intended=True,
                        has_evidence=False,
                        gap_type="no_runtime_trace",
                        description=(
                            f"Stage {intent.stage_name} is intended but produced no runtime "
                            f"trace events — it never executed under tracing, or the run "
                            f"was not instrumented"
                        ),
                    ))
                continue
            if ev.assertion_failures:
                gaps.append(GapAnalysis(
                    stage_name=intent.stage_name,
                    intended=True,
                    has_evidence=True,
                    gap_type="assertion_failed",
                    description=(
                        f"Stage {intent.stage_name} recorded AssertionError in "
                        f"{ev.assertion_failures} traced invocation(s) — validation "
                        f"actively failed at runtime (whether or not the stage "
                        f"tolerated it internally)"
                    ),
                ))
            elif not ev.completed and ev.in_flight == 0 and ev.invocations > 0:
                # Every traced invocation ended in unwinding.  A stage with
                # invocations still in flight is not unwound -- it is still
                # executing (or the tracer died, which in_flight surfaces).
                gaps.append(GapAnalysis(
                    stage_name=intent.stage_name,
                    intended=True,
                    has_evidence=True,
                    gap_type="stage_unwound",
                    description=(
                        f"Stage {intent.stage_name} never completed a traced invocation — "
                        f"every execution unwound with an exception"
                    ),
                ))
            elif (ev.completed
                  and ev.assertions_executed == 0
                  and ev.assertion_sites_total > 0):
                # Vacuity is assertion-anchored, deliberately.  An assertion
                # executes in BOTH outcomes (pass and fail), so an assertion
                # site never reached means the check genuinely never ran --
                # dead or early-exited validation, exactly what static source
                # shape cannot distinguish.  Enforcement constructs
                # (raise/sys.exit/return-false/error-log) are different: they
                # fire only on failure, so their non-firing in a successful
                # run is the healthy outcome, not vacuity -- when they DO
                # fire the event stream records positive liveness evidence.
                gaps.append(GapAnalysis(
                    stage_name=intent.stage_name,
                    intended=True,
                    has_evidence=True,
                    gap_type="vacuous_validation",
                    description=(
                        f"Stage {intent.stage_name} completed but reached none of its "
                        f"{ev.assertion_sites_total} assertion sites — dead or "
                        f"early-exited validation, indistinguishable from validated "
                        f"in static source shape"
                    ),
                ))

        return gaps

    def _compute_truth_score(
        self,
        intended: list[IntendedExecution],
        actual: list[ActualEvidence],
        gaps: list[GapAnalysis],
    ) -> float:
        """
        _compute_truth_score

        Purpose:
        Calculates a 0-100 truth score from runtime-measured quantities only:
        the fraction of intended stages with executed traces, the fraction
        whose traced execution actually exercised validation, and a gap
        penalty.  With no trace events both ratios are zero — static source
        shape cannot manufacture truth.
        """

        if not intended:
            return 0.0

        actual_map = {a.stage_name: a for a in actual}
        traced = sum(
            1 for i in intended
            if i.stage_name in actual_map and actual_map[i.stage_name].traced
        )
        validated = sum(
            1 for i in intended
            if i.stage_name in actual_map
            and actual_map[i.stage_name].traced
            and actual_map[i.stage_name].completed
            and actual_map[i.stage_name].assertion_failures == 0
            and (actual_map[i.stage_name].assertions_executed > 0
                 or actual_map[i.stage_name].validations_executed > 0)
        )
        gap_penalty = len(gaps) / max(len(intended), 1)

        coverage_ratio = traced / max(len(intended), 1)
        validation_ratio = validated / max(len(intended), 1)

        # LA-851: weights sum to 1.0 for perfect evidence.
        score = (coverage_ratio * 0.5 + validation_ratio * 0.5) * (1 - gap_penalty * 0.5)
        return round(max(0.0, min(1.0, score)) * 100, 2)
