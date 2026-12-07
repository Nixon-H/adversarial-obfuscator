"""
runtime_truth/monitor.py

Purpose:
Monitors "runtime truth" — the gap between what the build pipeline intends to
execute (phase calls in build.py) and what each phase actually does (its
assertions, validations, and function definitions). Produces a truth score.

Architectural Role:
Consumed by the release confidence scorer (F197) and the self-critique
engine (F200) to quantify execution integrity.

Security Relevance:
If intended execution paths lack runtime evidence (assertions, validations),
the pipeline may produce false confidence. The truth score measures how well
intent matches reality.
"""
from __future__ import annotations

import ast
import os
import sys
from dataclasses import dataclass, field
from typing import Any

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)


@dataclass
class IntendedExecution:
    """
    IntendedExecution

    Purpose:
    Captures an intended phase execution — the phase function call as declared
    in build.py, including its line number and optional flag gating.

    Lifecycle:
    Created during _parse_intended_execution().
    """
    stage_name: str
    line_number: int
    call_expression: str
    enabled_by_flag: str | None = None


@dataclass
class ActualEvidence:
    """
    ActualEvidence

    Purpose:
    Captures the actual evidence found in a phase file — assertions,
    validation patterns, and function definitions.

    Lifecycle:
    Created during _gather_actual_evidence().
    """
    stage_name: str
    file_path: str
    has_assertions: bool
    has_validations: bool
    assertion_count: int
    validation_keywords: list[str] = field(default_factory=list)
    function_defs: list[str] = field(default_factory=list)


@dataclass
class GapAnalysis:
    """
    GapAnalysis

    Purpose:
    Describes a gap between intended execution and actual evidence — a
    missing phase file, lack of validation, or low assertion count.

    Lifecycle:
    Created during _compute_gaps().
    """
    stage_name: str
    intended: bool
    has_evidence: bool
    gap_type: str
    description: str


# Keywords that indicate assertion/validation logic in phase files.
ASSERTION_KEYWORDS = {"assert", "verify", "validate", "check", "ensure", "confirm", "test"}
# Validation-shaped constructs. The old list included `if not x:` and bare
# `log(`/`logging.x` — patterns that match virtually every Python file, so
# has_validations was True everywhere and measured nothing. These are
# shaped like validation: raising errors, hard exits, explicit failure
# returns, and error/warning-level failure signalling.
VALIDATION_PATTERNS = [
    r"raise\s+\w*(Error|Exception)",
    r"sys\.exit\s*\(",
    r"return\s+False\b",
    r"print\s*\(.*(err|fail|warn)",
    r"log(?:ging)?\.(?:error|warning|critical)\s*\(",
    r"_?log\s*\([^)]*(?:ERROR|FAIL|error|fail)",
]


class RuntimeTruthMonitor:
    """
    RuntimeTruthMonitor

    Purpose:
    Compares intended pipeline execution (phase calls from build.py) against
    actual runtime evidence (assertions/validations in phase files) to produce
    a truth score.

    Lifecycle:
    Created on demand; record_runtime_truth() drives the full analysis.
    """
    def __init__(self, scripts_dir: str | None = None):
        # scripts/runtime_truth/monitor.py -> two dirnames up is the scripts/
        # directory itself. (The previous code appended another "scripts"
        # component, producing the nonexistent scripts/scripts and silently
        # emptying every scan that relied on the default.)
        self.scripts_dir = scripts_dir or os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))
        )

    def record_runtime_truth(self, build_dir: str | None = None) -> dict[str, Any]:
        """
        record_runtime_truth

        Purpose:
        Main entry point — parses intended execution, gathers actual evidence,
        computes gaps, and produces a truth score.

        Inputs:
        build_dir — build directory whose artifacts are executed for
        genuine runtime observation (LA-850: no longer unused)

        Outputs:
        Dict with intended_execution, actual_evidence, gaps, truth_score.
        """
        intended = self._parse_intended_execution()
        actual = self._gather_actual_evidence(intended)
        gaps = self._compute_gaps(intended, actual)
        truth_score = self._compute_truth_score(intended, actual, gaps)
        # LA-850: genuine runtime observation -- the static scan alone was
        # presented as runtime truth with build_dir explicitly unused.
        runtime_obs = self._observe_runtime_evidence(build_dir) if build_dir else {
            "observation_kind": "subprocess execution",
            "observed": False,
            "reason": "no build_dir supplied",
            "artifacts": [],
        }

        return {
            # LA-850: evidence-kind honesty -- static source scan and
            # subprocess execution are different evidence classes.
            "evidence_kinds": {
                "static_scan": "source text assertions/keywords -- not execution",
                "runtime_observation": runtime_obs.get("observation_kind"),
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
                    "file_path": a.file_path,
                    "has_assertions": a.has_assertions,
                    "has_validations": a.has_validations,
                    "assertion_count": a.assertion_count,
                    "validation_keywords": a.validation_keywords,
                    "function_defs": a.function_defs,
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

    def _parse_intended_execution(self) -> list[IntendedExecution]:
        """
        _parse_intended_execution

        Purpose:
        Parses build.py to extract phase_* function calls and the CLI flag
        that gates each one.

        Method (rewritten after the audit found the old model detected zero
        enabled flags on the real tree):

        1. The known phase-function names are collected by parsing every
           phases/phase*.py module for FunctionDefs — the old model compared
           call names against FILE names filtered by the retired phase prefix,
           which silently excluded every numbered phaseNN_xxx.py module.
        2. Every ast.Call node in build.py is examined, not only bare
           expression statements — real call sites are predominantly nested
           inside `if not stage_x(opts):` tests and assignments, which the
           old Expr-only walk never reaches.
        3. Enablement is derived from the actual guard structure: walking up
           the parent chain, the nearest enclosing If whose test references
           opts.<flag>/args.<flag> — with the call site inside the If body,
           not inside the test itself — is the controlling flag. The old
           model instead flagged proximity to parser.add_argument lines,
           which are clustered far away in the argument-parsing section and
           correlate with nothing.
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

        # 1. Known stage functions from the stages directory (any module
        #    starting with "stage", numbered or not).
        stage_functions: set[str] = set()
        stages_dir = os.path.join(self.scripts_dir, "stages")
        if os.path.isdir(stages_dir):
            for fname in os.listdir(stages_dir):
                if not (fname.startswith("stage") and fname.endswith(".py")):
                    continue
                fpath = os.path.join(stages_dir, fname)
                try:
                    with open(fpath, encoding="utf-8") as f:
                        ftree = ast.parse(f.read(), filename=fpath)
                    for fnode in ftree.body:
                        if isinstance(fnode, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            if fnode.name.startswith("stage"):
                                stage_functions.add(fnode.name)
                except (SyntaxError, OSError):
                    continue

        # 2. Parent map for guard-chain analysis.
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
                # Syntactic detection: anything called as phase_* in build.py
                # is an intended execution — even when no phase module defines
                # it, because that absence is exactly what the
                # missing_phase_file gap exists to report. (The
                # stage_functions set is therefore not a filter; it only
                # documents which phases do exist.)
                if cand.startswith("stage"):
                    fname = cand
                    break
            if fname is None:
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
        status, output presence, and duration -- genuine execution
        evidence, distinct from the static source scan which is labeled
        as such.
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

    def _gather_actual_evidence(
        self, intended: list[IntendedExecution]
    ) -> list[ActualEvidence]:
        """
        _gather_actual_evidence

        Purpose:
        For each intended execution, opens the corresponding phase file and
        counts assertions, validations, and function definitions.

        Inputs:
        intended — list of IntendedExecution entries

        Outputs:
        List of ActualEvidence entries for each found phase file.
        """

        evidence: list[ActualEvidence] = []
        stages_dir = os.path.join(self.scripts_dir, "stages")
        if not os.path.isdir(stages_dir):
            return evidence

        # Intended executions are keyed by the *called function* name, which
        # often differs from the module file name (stage_obfuscate() lives in
        # stage01_obfuscate.py). Build a function-name -> file map by parsing
        # each phase module once, so evidence is gathered from the file that
        # actually implements the called phase function rather than being
        # reported as a false "missing_phase_file" gap.
        function_file_map: dict[str, str] = {}
        for fname in os.listdir(stages_dir):
            # Numbered phase modules are named phaseNN_xxx.py — a plain
            # a plain underscore-anchored filter silently excludes all of them.
            if not (fname.startswith("stage") and fname.endswith(".py")):
                continue
            fpath = os.path.join(stages_dir, fname)
            try:
                with open(fpath, encoding="utf-8") as f:
                    ftree = ast.parse(f.read(), filename=fpath)
                for fnode in ftree.body:
                    if isinstance(fnode, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        function_file_map.setdefault(fnode.name, fpath)
            except (SyntaxError, OSError):
                continue

        for intent in intended:
            stage_file = os.path.join(stages_dir, f"{intent.stage_name}.py")
            if not os.path.exists(stage_file):
                stage_file = function_file_map.get(intent.stage_name, "")
            if not stage_file or not os.path.exists(stage_file):
                continue
            try:
                with open(stage_file, encoding="utf-8") as f:
                    source = f.read()
                tree = ast.parse(source, filename=stage_file)
            except (SyntaxError, OSError):
                continue

            func_defs = [
                n.name
                for n in ast.walk(tree)
                if isinstance(n, ast.FunctionDef)
            ]
            # LA-853: the pre-fix regex-matched raw SOURCE -- comments,
            # docstrings, string literals, and dead code all counted as
            # validation evidence.  Validation constructs are now
            # AST-verified: only real raise/exit/return-False/error-log
            # nodes in the execution structure count.
            found_keywords: list[str] = []
            for vnode in ast.walk(tree):
                if isinstance(vnode, ast.Raise):
                    found_keywords.append("raise")
                elif isinstance(vnode, ast.Call):
                    vfunc = vnode.func
                    vdotted = ""
                    vparts = []
                    while isinstance(vfunc, ast.Attribute):
                        vparts.append(vfunc.attr)
                        vfunc = vfunc.value
                    if isinstance(vfunc, ast.Name):
                        vparts.append(vfunc.id)
                    vdotted = ".".join(reversed(vparts))
                    if vdotted == "sys.exit":
                        found_keywords.append("sys.exit")
                    elif vdotted.endswith((".error", ".warning", ".critical")):
                        found_keywords.append("error-log")
                elif isinstance(vnode, ast.Return):
                    if isinstance(vnode.value, ast.Constant) and vnode.value.value is False:
                        found_keywords.append("return-false")
            found_keywords = sorted(set(found_keywords))

            assertions = [
                n for n in ast.walk(tree)
                if isinstance(n, ast.Assert)
            ]

            evidence.append(ActualEvidence(
                stage_name=intent.stage_name,
                file_path=stage_file,
                has_assertions=len(assertions) > 0,
                has_validations=len(found_keywords) > 0,
                assertion_count=len(assertions),
                validation_keywords=found_keywords[:5],
                function_defs=func_defs[:10],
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
        Compares intended vs. actual to identify missing phase files, phases
        without validation, and phases lacking assertions.

        Inputs:
        intended — list of IntendedExecution entries
        actual — list of ActualEvidence entries

        Outputs:
        List of GapAnalysis entries.
        """

        gaps: list[GapAnalysis] = []
        actual_map = {a.stage_name: a for a in actual}

        for intent in intended:
            ev = actual_map.get(intent.stage_name)
            if ev is None:
                gaps.append(GapAnalysis(
                    stage_name=intent.stage_name,
                    intended=True,
                    has_evidence=False,
                    gap_type="missing_phase_file",
                    description=f"Phase {intent.stage_name} has no corresponding file",
                ))
            elif not ev.has_assertions and not ev.has_validations:
                gaps.append(GapAnalysis(
                    stage_name=intent.stage_name,
                    intended=True,
                    has_evidence=True,
                    gap_type="no_validation",
                    description=f"Phase {intent.stage_name} has no assertions or validations "
                                f"(0 assertions, 0 validation keywords)",
                ))
            # NOTE: the old "low_assertion" gap type was removed. It fired
            # whenever a phase had zero ast.Assert statements — but asserts
            # are the wrong validation mechanism for production pipeline
            # code (stripped under python -O, no structured error paths),
            # so virtually every phase was permanently "gapped" and the
            # truth score measured the doctrine, not reality. Validation
            # presence is judged by validation-shaped constructs only.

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
        Calculates a 0-100 truth score based on coverage ratio, validation
        ratio, and gap penalty.

        Inputs:
        intended — list of IntendedExecution entries
        actual — list of ActualEvidence entries
        gaps — list of GapAnalysis entries

        Outputs:
        Float between 0.0 (no truth) and 100.0 (full truth).
        """

        if not intended:
            return 0.0

        actual_map = {a.stage_name: a for a in actual}
        phases_with_evidence = sum(
            1 for i in intended if i.stage_name in actual_map
        )
        # LA-852: the pre-fix counted only has_assertions while ignoring
        # the has_validations evidence the scanner collects -- phases
        # validating through raises/exits/error-returns scored as
        # unvalidated.  The ratio now reflects EITHER validation channel.
        phases_with_validation = sum(
            1 for i in intended
            if i.stage_name in actual_map
            and (actual_map[i.stage_name].has_assertions
                 or actual_map[i.stage_name].has_validations)
        )
        phases_with_gaps = len(gaps)

        coverage_ratio = phases_with_evidence / max(len(intended), 1)
        validation_ratio = phases_with_validation / max(len(intended), 1)
        gap_penalty = phases_with_gaps / max(len(intended), 1)

        # LA-851: weights must sum to 1.0 for perfect evidence -- 0.4+0.4
        # capped every conceivable scan at 80/100.
        score = (coverage_ratio * 0.5 + validation_ratio * 0.5) * (1 - gap_penalty * 0.5)
        return round(max(0.0, min(1.0, score)) * 100, 2)
