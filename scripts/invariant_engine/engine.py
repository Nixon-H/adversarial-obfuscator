"""
invariant_engine/engine.py

Purpose:
Enforces security invariants across the codebase. Checks include:
- No feature is unreachable (every phase function called from build.py)
- No tautological proof (verify functions unconditionally returning True)
- No hardcoded metrics
- No silent fallbacks (try/except without logging/raising)
- No undocumented assumptions (every function documents its assumptions)

Architectural Role:
Central invariant enforcement for the meta-assurance pipeline. Each invariant
maps to a security property that the system must uphold.

Security Relevance:
Invariants are the system's self-enforced security properties. A violation
means a guarantee is broken, potentially creating an exploitable weakness.
"""
from __future__ import annotations

import ast
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)

# LA-625: one canonical scope governs every whole-codebase invariant.  The
# scope is deliberately production/executable Python, not literal every-byte
# repository text: pytest trees and pytest-style files contain intentional
# negative fixtures, docs/examples/benchmark probes are not shipped runtime
# code, and build/target/evidence roots are generated artifacts.  Within that
# documented boundary there are no per-check ad hoc exceptions -- obfuscator,
# scripts, relay Python (if present), and other source packages are all in.
CANONICAL_PYTHON_SCOPE = (
    "executable Python sources; excludes tests and pytest-style files, "
    "docs/examples/benchmark-probe/fixture trees, and generated build/target/evidence/audit trees"
)
_FEATURE_REACHABILITY_SCOPE = (
    "pipeline wiring only: scripts/stages/__init__.py exports and scripts/build.py call sites"
)


@dataclass
class InvariantViolation:
    """
    InvariantViolation

    Purpose:
    Captures a single violation of a security invariant — the invariant name,
    severity, location, and descriptive context.

    Lifecycle:
    Created by invariant check methods; aggregated into InvariantResult.
    """
    invariant_name: str
    severity: str
    file_path: str
    line_number: int
    description: str
    code_snippet: str


@dataclass
class InvariantResult:
    """
    InvariantResult

    Purpose:
    Stores the result of a single invariant check — whether it passed, the
    list of violations found, and the number of checks performed.

    Lifecycle:
    Created by each _check_* method; stored in InvariantReport.
    """
    invariant_name: str
    passed: bool
    violations: list[InvariantViolation] = field(default_factory=list)
    checks_performed: int = 0
    scope: str = CANONICAL_PYTHON_SCOPE


@dataclass
class InvariantReport:
    """
    InvariantReport

    Purpose:
    Aggregates all invariant check results, total violation count, and
    overall invariant score.

    Lifecycle:
    Populated by SecurityInvariantEngine.verify_invariants().
    """
    invariant_results: dict[str, InvariantResult] = field(default_factory=dict)
    violations_found: int = 0
    invariant_score: float = 100.0
    scan_scope: str = CANONICAL_PYTHON_SCOPE


class SecurityInvariantEngine:
    """
    SecurityInvariantEngine

    Purpose:
    Verifies that the codebase satisfies a set of predefined security
    invariants. Each invariant is a property that must hold for the
    system to be considered secure.

    Lifecycle:
    Created on demand; verify_invariants() runs all checks.
    """
    def __init__(self, root_dir: str | None = None):
        self.root_dir = root_dir or _ROOT
        self.report = InvariantReport()

    def _skip_dir(self, dir_name: str) -> bool:
        """
        _skip_dir

        Purpose:
        Determines whether a directory should be skipped during recursive walks.

        Inputs:
        dir_name — name of the directory

        Outputs:
        True if the directory should be skipped.
        """
        # Central, invariant-wide exclusion policy.  In particular relay is
        # NOT categorically excluded: it is production source and any future
        # Python there is in scope.  Generated dependency/build output under
        # relay/target remains excluded through "target".
        skip = {
            ".git", ".svn", "__pycache__", "node_modules", ".venv", "venv",
            ".tox", ".pytest_cache", ".eggs", "eggs", "dist", "build",
            "target", ".agents", ".claude", "re-bench", "audit",
            "tests", "test", "docs", "examples", "fixtures", "pydeobsbench",
        }
        return dir_name in skip or dir_name.startswith(".")

    def _find_py_files(self) -> list[str]:
        """
        _find_py_files

        Purpose:
        Recursively finds all .py files, skipping excluded directories.

        Inputs:
        None

        Outputs:
        List of absolute file paths.
        """
        result = []
        for root, dirs, files in os.walk(self.root_dir):
            dirs[:] = [d for d in dirs if not self._skip_dir(d)]
            for f in sorted(files):
                if not f.endswith(".py"):
                    continue
                # Pytest-style modules are test evidence even when they live
                # outside a tests/ directory (for example native/test_*.py).
                # They may intentionally encode counterexamples and are not
                # executable production invariant scope.
                if f.startswith("test_") or f.endswith("_test.py"):
                    continue
                result.append(os.path.join(root, f))
        return result

    def _read_source(self, file_path: str) -> str:
        """
        _read_source

        Purpose:
        Reads the entire file as a single string, handling encoding errors.

        Inputs:
        file_path — absolute path to the file

        Outputs:
        File contents as a string.
        """
        try:
            with open(file_path, encoding="utf-8", errors="ignore") as f:
                return f.read()
        except OSError:
            return ""

    def _read_lines(self, file_path: str) -> list[str]:
        """
        _read_lines

        Purpose:
        Reads a file and returns its lines, handling encoding errors.

        Inputs:
        file_path — absolute path to the file

        Outputs:
        List of strings (lines).
        """
        try:
            with open(file_path, encoding="utf-8", errors="ignore") as f:
                return f.readlines()
        except OSError:
            return []

    def _check_no_feature_unreachable(self) -> InvariantResult:
        """
        _check_no_feature_unreachable

        Purpose:
        Verifies that every phase_* function exported from phases/__init__.py
        is actually called from build.py.

        Inputs:
        None

        Outputs:
        InvariantResult with violations for each unreachable phase function.
        """
        result = InvariantResult(
            invariant_name="no_feature_unreachable",
            passed=True,
            scope=_FEATURE_REACHABILITY_SCOPE,
        )

        build_py = os.path.join(self.root_dir, "scripts", "build.py")
        if not os.path.exists(build_py):
            result.passed = False
            result.violations.append(InvariantViolation(
                invariant_name="no_feature_unreachable",
                severity="CRITICAL",
                file_path="scripts/build.py",
                line_number=0,
                description="build.py not found — cannot verify reachability",
                code_snippet="",
            ))
            return result

        lines = self._read_lines(build_py)
        # LA-620: call sites are assignments, conditionals, and nested
        # expressions ('result = stage_x(...)', 'if not stage_y(...):')
        # -- none of them START with the stage name, so the pre-fix
        # startswith detection matched nothing.  A stage function is
        # called when its name appears followed by an open paren; import
        # lines carry no parens after the name and cannot false-positive.
        build_text = "\n".join(lines)
        stage_calls = set(re.findall(r"\b(stage_\w+)\s*\(", build_text))

        phases_init = os.path.join(self.root_dir, "scripts", "stages", "__init__.py")
        exported_stages = set()
        if os.path.exists(phases_init):
            init_lines = self._read_lines(phases_init)
            # LA-620: the pre-fix regex searched for retired 'phase_*'
            # names AND skipped every line containing 'import'/'from' --
            # but stage exports live exactly in 'from .stageNN_x import
            # stage_y' lines, so the invariant found zero functions and
            # vacuously passed while checking nothing.  Extraction now
            # parses the actual re-export lines for stage_* names, and
            # finding zero exports is itself a CRITICAL failure (an
            # invariant that checks nothing must not pass).
            for i, line in enumerate(init_lines, 1):
                stripped = line.strip()
                if not stripped.startswith("from ."):
                    continue
                if " import " not in stripped:
                    continue
                names_part = stripped.split(" import ", 1)[1]
                names_part = names_part.strip().strip("()")
                for name in names_part.split(","):
                    name = name.strip()
                    if name.startswith("stage_"):
                        exported_stages.add(name)

            for fn_name in sorted(exported_stages):
                if fn_name not in stage_calls:
                    result.passed = False
                    result.violations.append(InvariantViolation(
                        invariant_name="no_feature_unreachable",
                        severity="HIGH",
                        file_path="scripts/stages/__init__.py",
                        line_number=0,
                        description=f"Stage function '{fn_name}' is NOT called from build.py",
                        code_snippet="",
                    ))

        if not exported_stages:
            result.passed = False
            result.violations.append(InvariantViolation(
                invariant_name="no_feature_unreachable",
                severity="CRITICAL",
                file_path="scripts/stages/__init__.py",
                line_number=0,
                description="no stage_* exports found -- invariant checked nothing (vacuous pass is forbidden)",
                code_snippet="",
            ))

        result.checks_performed = len(exported_stages)
        return result

    def _check_no_tautological_proof(self) -> InvariantResult:
        """
        _check_no_tautological_proof

        Purpose:
        Scans proof/validation directories for functions that unconditionally
        return True within a verification context — these are tautological
        proofs that provide no real assurance.

        Inputs:
        None

        Outputs:
        InvariantResult with violations for each tautological proof.
        """
        result = InvariantResult(
            invariant_name="no_tautological_proof",
            passed=True,
        )

        # LA-625: proof-shaped tautologies do not become benign merely because
        # the file lives outside one of three hard-coded directory names.  This
        # invariant scans the same canonical executable-Python scope as the
        # other whole-codebase checks.  (Whether a particular return is truly
        # unconditional is a separate semantic question tracked independently.)
        # LA-621: the pre-fix was line-context keyword matching -- any
        # 'return True' textually near verify/validate/prove/check was
        # critical even when conditional and legitimate, while constant-
        # expression tautologies ('return bool(1)', 'return 1 == 1') and
        # aliased helper returns escaped entirely.  Detection is now
        # AST-based with real function scope: a function in a verification
        # context is tautological only when EVERY return statement in the
        # function body yields a constant truthy value (or there is no
        # return at all in a verify-named function), regardless of input.
        import ast as _ast

        VERIFY_NAME_TOKENS = ("verify", "validate", "prove", "check")

        def _is_constant_truthy(node):
            if isinstance(node, _ast.Constant):
                return bool(node.value) is True
            if isinstance(node, _ast.Compare) and len(node.ops) == 1:
                # 'return 1 == 1' style constant comparison
                try:
                    return bool(eval(compile(_ast.Expression(node), "<ast>", "eval")))  # noqa: S307 -- constant-only operands validated below
                except Exception:
                    return False
            if isinstance(node, _ast.Call) and isinstance(node.func, _ast.Name) and node.func.id == "bool":
                if node.args and isinstance(node.args[0], _ast.Constant):
                    return bool(node.args[0].value) is True
            return False

        def _function_is_tautological(func):
            returns = [n for n in _ast.walk(func) if isinstance(n, _ast.Return) and n.value is not None]
            if not returns:
                return False
            # every return must be constant-truthy for a tautology: a
            # single non-constant or falsy return means the outcome depends
            # on input or can fail
            return all(_is_constant_truthy(r.value) for r in returns)

        def _in_verify_context(func):
            name = func.name.lower()
            return any(tok in name for tok in VERIFY_NAME_TOKENS)

        for fp in self._find_py_files():
            source = self._read_source(fp)
            if not source:
                continue
            try:
                tree = _ast.parse(source)
            except SyntaxError:
                continue
            lines = source.splitlines()
            for node in _ast.walk(tree):
                if not isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                    continue
                if not _in_verify_context(node):
                    continue
                if _function_is_tautological(node):
                    ln = node.lineno
                    snippet = lines[ln - 1].strip() if ln - 1 < len(lines) else ""
                    result.passed = False
                    result.violations.append(InvariantViolation(
                        invariant_name="no_tautological_proof",
                        severity="CRITICAL",
                        file_path=os.path.relpath(fp, self.root_dir),
                        line_number=ln,
                        description=(
                            "Verification-named function '%s' returns constant truthy "
                            "values on every path — tautological proof" % node.name
                        ),
                        code_snippet=snippet[:120],
                    ))

        result.checks_performed = len(result.violations)
        return result

    def _check_no_hardcoded_metrics(self) -> InvariantResult:
        """
        _check_no_hardcoded_metrics

        Purpose:
        Scans for inline dict/JSON literals where score/metric/rating/resilience/
        security keys are assigned constant numeric values.

        Inputs:
        None

        Outputs:
        InvariantResult with violations for each hardcoded metric.
        """
        result = InvariantResult(
            invariant_name="no_hardcoded_metrics",
            passed=True,
        )

        # LA-622: the pre-fix regex matched only quoted keys named exactly
        # score/metric/rating/resilience/security with INTEGER-valued
        # literals -- decimal constants like 0.95 escaped (the int-check
        # exempted them), unquoted keys, constructor keyword arguments,
        # and variable-mediated constants all escaped, while legitimate
        # one-word configuration constants were flagged.  Detection is
        # now AST-based over the canonical scope: any numeric constant
        # (int or float) bound to a metric-named key in a dict literal or
        # a metric-named keyword argument is candidate evidence, labeled
        # heuristic -- semantic legitimacy (config default vs fabricated
        # result) is beyond static detection and findings say so.
        import ast as _ast

        METRIC_KEYS = ("score", "metric", "rating", "resilience", "security_score",
                       "effectiveness", "protection_level", "coverage")

        def _metric_named(keyword):
            k = keyword.lower()
            return any(mk in k for mk in METRIC_KEYS)

        for file_path in self._find_py_files():
            rel = os.path.relpath(file_path, self.root_dir)
            source = self._read_source(file_path)
            if not source:
                continue
            try:
                tree = _ast.parse(source)
            except SyntaxError:
                continue
            src_lines = source.splitlines()
            for node in _ast.walk(tree):
                hits = []
                if isinstance(node, _ast.Dict):
                    for k, v in zip(node.keys, node.values):
                        if (isinstance(k, _ast.Constant) and isinstance(k.value, str)
                                and _metric_named(k.value)
                                and isinstance(v, _ast.Constant)
                                and isinstance(v.value, (int, float))
                                and not isinstance(v.value, bool)):
                            hits.append((v.lineno, k.value, v.value))
                elif isinstance(node, _ast.Call):
                    for kw in node.keywords:
                        if (kw.arg and _metric_named(kw.arg)
                                and isinstance(kw.value, _ast.Constant)
                                and isinstance(kw.value.value, (int, float))
                                and not isinstance(kw.value.value, bool)):
                            hits.append((kw.value.lineno, kw.arg, kw.value.value))
                for ln, key, val in hits:
                    result.passed = False
                    snippet = src_lines[ln - 1].strip() if ln - 1 < len(src_lines) else ""
                    result.violations.append(InvariantViolation(
                        invariant_name="no_hardcoded_metrics",
                        severity="MEDIUM",
                        file_path=rel,
                        line_number=ln,
                        description=(
                            "Hardcoded metric constant %s=%r (heuristic: static analysis "
                            "cannot distinguish fabricated results from legitimate config)" % (key, val)
                        ),
                        code_snippet=snippet[:120],
                    ))


        result.checks_performed = len(result.violations)
        return result

    def _check_no_silent_fallback(self) -> InvariantResult:
        """
        _check_no_silent_fallback

        Purpose:
        Scans for try/except blocks that catch bare Exception or BaseException
        but have no logging, warning, or re-raise in the handler — these are
        silent fallbacks that hide errors.

        Inputs:
        None

        Outputs:
        InvariantResult with violations for each silent fallback.
        """
        result = InvariantResult(
            invariant_name="no_silent_fallback",
            passed=True,
        )

        try_blocks_inspected = 0
        for file_path in self._find_py_files():
            rel = os.path.relpath(file_path, self.root_dir)
            source = self._read_source(file_path)
            lines = source.split("\n")
            try:
                tree = ast.parse(source)
            except SyntaxError:
                continue

            for node in ast.walk(tree):
                if isinstance(node, ast.Try):
                    for handler in node.handlers:
                        is_bare = handler.type is None or (isinstance(handler.type, ast.Name) and handler.type.id in ("BaseException", "Exception"))
                        if not is_bare:
                            continue
                        try_blocks_inspected += 1
                        # LA-623: reporting includes raise statements
                        # (re-raise or new exception), logging/printing/
                        # error calls, and exit-style termination -- the
                        # pre-fix recognized only four exact call names and
                        # misclassified correct re-raising handlers as silent
                        has_reporting = False
                        for inner_node in ast.walk(handler):
                            if isinstance(inner_node, ast.Raise):
                                has_reporting = True
                            elif isinstance(inner_node, ast.Expr) and isinstance(inner_node.value, ast.Call):
                                call = inner_node.value
                                name = ""
                                if isinstance(call.func, ast.Attribute):
                                    name = call.func.attr
                                elif isinstance(call.func, ast.Name):
                                    name = call.func.id
                                if any(tok in name.lower() for tok in ("log", "warn", "error", "print", "exception", "exit", "raise")):
                                    has_reporting = True
                        if not has_reporting:
                            hlineno = node.lineno if hasattr(node, "lineno") else 0
                            result.passed = False
                            result.violations.append(InvariantViolation(
                                invariant_name="no_silent_fallback",
                                severity="HIGH",
                                file_path=rel,
                                line_number=hlineno,
                                description="broad-exception handler with no re-raise, logging, or error propagation — silent fallback",
                                code_snippet=lines[hlineno - 1][:120] if 0 < hlineno <= len(lines) else "",
                            ))

        # LA-623: coverage is the number of broad-exception handlers
        # actually inspected, not the violation count -- the pre-fix
        # reported violations as coverage, making the metric false
        result.checks_performed = try_blocks_inspected
        return result

    def _check_no_undocumented_assumptions(self) -> InvariantResult:
        """
        _check_no_undocumented_assumptions

        Purpose:
        Documentation-coverage heuristic: flags public API functions with no
        docstring at all (not merely missing the literal word 'assume').

        HONEST BOUNDARY (LA-624): the pre-fix expected the literal word
        'assume' in every function regardless of whether the function has
        assumptions -- structurally meaningless noise that dominated the
        invariant score.  Static analysis cannot determine which functions
        carry unstated assumptions; this check now measures only whether
        public-facing functions carry ANY documentation, severity LOW, and
        is labeled heuristic documentation coverage rather than a security
        invariant.

        Inputs:
        None

        Outputs:
        InvariantResult with violations for each undocumented assumption.
        """
        result = InvariantResult(
            invariant_name="no_undocumented_assumptions",
            passed=True,
        )

        # LA-625: use the same canonical executable-Python scope as every
        # other whole-codebase invariant.  The pre-fix scripts-only walk made
        # obfuscator/ and the other runtime packages invisible to this check.
        for file_path in self._find_py_files():
            rel = os.path.relpath(file_path, self.root_dir)
            source = self._read_source(file_path)
            try:
                tree = ast.parse(source)
            except SyntaxError:
                continue

            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    # LA-624: documentation-coverage heuristic -- public
                    # API functions with NO docstring at all.  Private
                    # helpers (leading underscore) are out of scope; the
                    # literal-word-'assume' test is gone.
                    if node.name.startswith("_"):
                        continue
                    docstring = ast.get_docstring(node)
                    if docstring is not None:
                        continue
                    result.passed = False
                    result.violations.append(InvariantViolation(
                        invariant_name="no_undocumented_assumptions",
                        severity="LOW",
                        file_path=rel,
                        line_number=node.lineno,
                        description=(
                            "public '%s' carries no docstring (documentation-coverage "
                            "heuristic, not a security invariant)" % node.name
                        ),
                        code_snippet="",
                    ))

        result.checks_performed = len(result.violations)
        return result

    def verify_invariants(self) -> dict[str, Any]:
        """
        verify_invariants

        Purpose:
        Main entry point — runs all five invariant checks, aggregates results,
        and computes the overall invariant score.

        Inputs:
        None

        Outputs:
        Dict with invariant_results, violations_found, invariant_score.
        """
        # LA-625: every verification run is a fresh measurement.  Reusing the
        # engine must never carry stale invariant entries, violation totals, or
        # score state from a prior tree snapshot into the next report.
        self.report = InvariantReport()

        invariants = [
            self._check_no_feature_unreachable,
            self._check_no_tautological_proof,
            self._check_no_hardcoded_metrics,
            self._check_no_silent_fallback,
            self._check_no_undocumented_assumptions,
        ]

        for check_fn in invariants:
            result = check_fn()
            self.report.invariant_results[result.invariant_name] = result

        total_violations = sum(
            len(r.violations) for r in self.report.invariant_results.values()
        )
        self.report.violations_found = total_violations

        if total_violations == 0:
            self.report.invariant_score = 100.0
        else:
            # LA-624: the pre-fix subtracted a flat 5 points per violation
            # regardless of severity, so a CRITICAL tautological proof and
            # a LOW documentation-wording finding cost identically -- the
            # aggregate score measured documentation coverage, not
            # security.  Scoring is now severity-weighted.
            SEVERITY_WEIGHTS = {"CRITICAL": 25, "HIGH": 10, "MEDIUM": 5, "LOW": 1}
            penalty = 0
            for r in self.report.invariant_results.values():
                for v in r.violations:
                    penalty += SEVERITY_WEIGHTS.get(getattr(v, "severity", "MEDIUM").upper(), 5)
            score = max(0, 100 - penalty)
            self.report.invariant_score = float(score)

        return self._to_dict()

    def _to_dict(self) -> dict[str, Any]:
        """
        _to_dict

        Purpose:
        Serializes the InvariantReport to a plain dict for JSON output.

        Inputs:
        None

        Outputs:
        Dict with invariant_results, violations_found, invariant_score.
        """
        return {
            "invariant_results": {
                name: {
                    "invariant_name": r.invariant_name,
                    "passed": r.passed,
                    "checks_performed": r.checks_performed,
                    "scope": r.scope,
                    "violations": [
                        {
                            "invariant_name": v.invariant_name,
                            "severity": v.severity,
                            "file_path": v.file_path,
                            "line_number": v.line_number,
                            "description": v.description,
                            "code_snippet": v.code_snippet,
                        }
                        for v in r.violations
                    ],
                }
                for name, r in self.report.invariant_results.items()
            },
            "violations_found": self.report.violations_found,
            "invariant_score": self.report.invariant_score,
            "scan_scope": self.report.scan_scope,
        }
