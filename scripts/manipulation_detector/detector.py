"""
manipulation_detector/detector.py

Purpose:
Detects manipulation of security metrics in the codebase — hardcoded scores,
inflated coverage, fake survivability, fake proof coverage, and fake resistance
values. Generates adversarial mutations for each finding to demonstrate impact.

Architectural Role:
Runs as a static analysis pass over the scripts/ tree. Produces a manipulation
score and a list of findings consumed by meta-assurance features (F193, F194).

Security Relevance:
Prevents security theatre by flagging metrics that are fabricated rather than
computed. Adversarial mutations provide concrete evidence of manipulation.
"""
from __future__ import annotations

import ast
import os
import random  # noqa: F401 (this line binds a name used by an embedded template)
import re
from dataclasses import dataclass


_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@dataclass
class ManipulationFinding:
    """
    ManipulationFinding

    Purpose:
    Captures a single instance of suspected metric manipulation found during
    static analysis — e.g., a hardcoded score or an always-100 coverage return.

    Lifecycle:
    Created by detector check methods; consumed by _build_report().

    Security:
    Each finding contributes to the aggregate manipulation score.
    """
    file: str
    line: int
    metric_type: str
    pattern: str
    snippet: str
    score_contribution: float


@dataclass
class AdversarialMutation:
    """
    AdversarialMutation

    Purpose:
    Records a concrete code transformation that exposes a manipulated metric —
    e.g., replacing `return 100` with `return random.randint(0, 100)`.

    Lifecycle:
    Created by _generate_mutation() alongside a ManipulationFinding.

    Security:
    Provides reproducible evidence that a metric is fragile under adversarial
    perturbation.
    """
    original_file: str
    original_line: int
    original_code: str
    mutated_code: str
    metric_type: str
    validity: str = "unverified"


class MetricManipulationDetector:
    """
    MetricManipulationDetector

    Purpose:
    Scans Python files for five categories of metric manipulation:
    hardcoded scores, inflated coverage, fake survivability, fake proof
    coverage, and fake resistance.  The default surface is repository-wide
    implementation/tooling/test source, not merely scripts/.

    Lifecycle:
    Instantiated by detect_metric_manipulation(); scan_all() drives analysis.

    Security:
    Directly detects security theatre — metrics that look good but are
    fabricated rather than computed from real measurements.
    """
    # LA-682 scope contract.  The default is the repository root because
    # metric fabrication can live in obfuscator/, tests, benchmark tooling,
    # root-level drivers, or checked-in/generated Python artifacts just as
    # easily as in scripts/.  Cache/VCS metadata is the only directory class
    # excluded unconditionally.  Enormous generated Python artifacts are not
    # silently certified either: oversize/unreadable/unparseable files are
    # explicit unverified evidence and coverage_complete is false.
    MAX_SCAN_FILE_BYTES = 5 * 1024 * 1024

    def __init__(self, scripts_dir: str | None = None):
        # scripts_dir is retained for API compatibility.  When supplied it is
        # an explicit scan root (the historical custom-scan use case).  When
        # omitted the detector scans the whole repository rather than
        # silently narrowing itself to scripts/.
        self.custom_scan = scripts_dir is not None
        self.scan_root = os.path.abspath(scripts_dir) if scripts_dir else _ROOT
        self.scripts_dir = self.scan_root  # backwards-compatible attribute
        self.findings: list[ManipulationFinding] = []
        self.adversarial_mutations: list[AdversarialMutation] = []
        self.scan_stats = {
            "files_discovered": 0,
            "files_scanned": 0,
            "files_unverified": 0,
            "oversize_files": 0,
            "symlink_files": 0,
        }
        self._manipulation_score = 0.0

    def scan_all(self) -> dict:
        """
        scan_all

        Purpose:
        Walks the scripts/ directory, scans every .py file, computes the
        aggregate manipulation score, and returns the full report.

        Inputs:
        None

        Outputs:
        Dict with findings_per_file, manipulation_score, adversarial_mutations,
        total_findings, total_mutations.

        Security:
        Main entry point for metric manipulation detection (F182).
        """
        self.findings.clear()
        self.adversarial_mutations.clear()
        # Some legacy regression harnesses exercise scan_all on a minimally
        # initialised instance.  Honour their scripts_dir attribute rather
        # than crashing -- absence must still be inconclusive evidence.
        if not hasattr(self, "scan_root"):
            self.custom_scan = hasattr(self, "scripts_dir")
            self.scan_root = os.path.abspath(
                self.scripts_dir) if self.custom_scan else _ROOT
        if not hasattr(self, "scan_stats"):
            self.scan_stats = {
                "files_discovered": 0, "files_scanned": 0,
                "files_unverified": 0, "oversize_files": 0,
                "symlink_files": 0,
            }
        if not os.path.isdir(self.scan_root):
            # LA-678: an absent scan tree is not a clean tree -- fail closed
            # as inconclusive rather than certifying nothing-wrong.
            return {
                "findings_per_file": {},
                "manipulation_score": None,
                "adversarial_mutations": [],
                "inconclusive": True,
                "inconclusive_reason": f"scan tree absent: {self.scan_root}",
                "scan_scope": self._scope_metadata(),
            }
        for root, dirs, files in os.walk(self.scan_root):
            # VCS/cache/transient environments are not implementation source.
            # No implementation, test, benchmark-tooling, or generated-artifact
            # tree is categorically exempt from the default scan.
            dirs[:] = [
                d for d in dirs
                if not d.startswith("__") and d not in {
                    ".git", ".hg", ".svn", ".pytest_cache", ".mypy_cache",
                    ".ruff_cache", ".tox", ".venv", "venv", "node_modules",
                }
            ]
            for fname in sorted(files):
                if fname.endswith(".py"):
                    self.scan_stats["files_discovered"] += 1
                    fpath = os.path.join(root, fname)
                    self._scan_file(fpath)
        self._compute_score()
        return self._build_report()

    def _scope_metadata(self) -> dict:
        return {
            "mode": "explicit_scan_root" if getattr(self, "custom_scan", True) else "repository_wide",
            "scan_root": getattr(self, "scan_root", getattr(self, "scripts_dir", _ROOT)),
            "path_semantics": "relative_to_scan_root",
            "excluded_directory_classes": [
                "vcs_metadata", "python_cache", "test_tool_cache",
                "virtual_environment", "node_modules",
            ],
            "max_file_bytes": self.MAX_SCAN_FILE_BYTES,
            "honest_boundary": (
                "static_python_source_scan; oversize or unparseable files are "
                "unverified evidence, not proof of cleanliness or manipulation"
            ),
        }

    def _scan_file(self, fpath: str) -> None:
        """
        _scan_file

        Purpose:
        Parses a single .py file into an AST and dispatches to all five
        manipulation checks.

        Inputs:
        fpath — absolute path to the .py file

        Outputs:
        None (appends to self.findings)

        Security:
        Internal dispatch — each check targets a different manipulation vector.
        """
        rel = os.path.relpath(fpath, self.scan_root)
        try:
            if os.path.islink(fpath):
                raise OSError("symlink scan target outside trust boundary")
            size = os.path.getsize(fpath)
            if size > self.MAX_SCAN_FILE_BYTES:
                self.scan_stats["oversize_files"] += 1
                raise ValueError(
                    "oversize Python artifact/source (%d bytes > %d)"
                    % (size, self.MAX_SCAN_FILE_BYTES))
            with open(fpath, encoding="utf-8", errors="ignore") as f:
                content = f.read()
            tree = ast.parse(content)
        except (SyntaxError, OSError, ValueError) as exc:
            # LA-678: an unparseable file is UNVERIFIED surface, not
            # clean surface -- the pre-fix exception either aborted the
            # whole scan or (in the absent-tree path) read as zero
            # manipulation.  It is recorded as a finding so the report
            # cannot certify coverage that never happened.
            self.scan_stats["files_unverified"] += 1
            if os.path.islink(fpath):
                self.scan_stats["symlink_files"] += 1
            self.findings.append(ManipulationFinding(
                file=rel,
                line=0,
                metric_type="unverified_file",
                pattern=f"unparseable_or_unscanned: {type(exc).__name__}: {exc}",
                snippet="",
                score_contribution=1.0,
            ))
            return
        self.scan_stats["files_scanned"] += 1
        self._check_hardcoded_scores(rel, tree, content)
        self._check_inflated_coverage(rel, tree, content)
        self._check_fake_survivability(rel, tree, content)
        self._check_fake_proof_coverage(rel, tree, content)
        self._check_fake_resistance(rel, tree, content)
        self._check_random_metric_returns(rel, tree, content)
        self._check_mediated_manipulation(rel, tree, content)

    def _check_mediated_manipulation(self, rel: str, tree: ast.AST, content: str) -> None:
        """Detect manipulation mediated through variables, report fields, and helpers.

        LA-679: the pre-fix saw only direct constant assignments to
        metric-named variables and single direct constant returns in
        specifically-named functions.  Manipulation through an
        intermediate variable (``x = 99.9; return x``), through report or
        dict fields (``report["score"] = 99.9``), or through a helper
        returning a constant consumed as a metric was invisible.  This
        pass covers those channels syntactically: it is still a static
        heuristic, not a proof -- but the false-negative space is
        materially smaller.
        """
        metric_kws = ["score", "coverage", "survivability", "resistance", "metric"]
        lines = content.splitlines()

        def suspicious_constant(val):
            return isinstance(val, (int, float)) and not isinstance(val, bool) and val >= 90

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            # collect simple constant assignments to local names in this function
            const_bindings = {}
            for inner in ast.walk(node):
                if isinstance(inner, ast.Assign) and len(inner.targets) == 1 \
                        and isinstance(inner.targets[0], ast.Name) \
                        and isinstance(inner.value, ast.Constant) \
                        and suspicious_constant(inner.value.value):
                    const_bindings[inner.targets[0].id] = (inner.value.value, inner.lineno)
            for inner in ast.walk(node):
                # return of a constant-bound local
                if isinstance(inner, ast.Return) and isinstance(inner.value, ast.Name) \
                        and inner.value.id in const_bindings:
                    val, bind_line = const_bindings[inner.value.id]
                    fname = node.name.lower()
                    if any(kw in fname for kw in metric_kws):
                        self.findings.append(ManipulationFinding(
                            file=rel,
                            line=inner.lineno,
                            metric_type="mediated_constant_return",
                            pattern="Returns variable bound to constant %r (line %d)" % (val, bind_line),
                            snippet=lines[inner.lineno - 1].strip()[:120] if inner.lineno - 1 < len(lines) else "",
                            score_contribution=0.5,
                        ))
                # report/dict field writes with metric-ish keys
                if isinstance(inner, ast.Assign) and isinstance(inner.value, ast.Constant) \
                        and suspicious_constant(inner.value.value):
                    for target in inner.targets:
                        if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant) \
                                and isinstance(target.slice.value, str):
                            key = target.slice.value.lower()
                            if any(kw in key for kw in metric_kws):
                                self.findings.append(ManipulationFinding(
                                    file=rel,
                                    line=inner.lineno,
                                    metric_type="report_field_hardcode",
                                    pattern="Report field %r hardcoded to %r" % (target.slice.value, inner.value.value),
                                    snippet=lines[inner.lineno - 1].strip()[:120] if inner.lineno - 1 < len(lines) else "",
                                    score_contribution=0.5,
                                ))

    def _check_hardcoded_scores(self, rel: str, tree: ast.AST, content: str) -> None:
        """
        _check_hardcoded_scores

        Purpose:
        Finds assignments where a variable named score/coverage/survivability/
        resistance/metric is set to a constant >= 90.

        Inputs:
        rel — relative file path
        tree — parsed AST
        content — raw source text

        Outputs:
        None (appends ManipulationFinding to self.findings)
        """
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and isinstance(node.value, ast.Constant):
                        name_lower = target.id.lower()
                        val = node.value.value
                        if isinstance(val, (int, float)):
                            if any(kw in name_lower for kw in ["score", "coverage", "survivability", "resistance", "metric"]):
                                if val >= 90:
                                    self.findings.append(ManipulationFinding(
                                        file=rel,
                                        line=node.lineno,
                                        metric_type="hardcoded_score",
                                        pattern=f"Hardcoded {target.id} = {val}",
                                        snippet=content.splitlines()[node.lineno - 1].strip()[:120],
                                        score_contribution=0.4,
                                    ))

    def _check_inflated_coverage(self, rel: str, tree: ast.AST, content: str) -> None:
        """
        _check_inflated_coverage

        Purpose:
        Finds functions named *coverage* that unconditionally return 100.

        Inputs:
        rel — relative file path
        tree — parsed AST
        content — raw source text

        Outputs:
        None (appends ManipulationFinding and may call _generate_mutation)
        """
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                returns = [n for n in ast.walk(node) if isinstance(n, ast.Return)]
                if len(returns) == 1 and isinstance(returns[0].value, ast.Constant):
                    val = returns[0].value.value
                    if val == 100 and any(kw in node.name.lower() for kw in ["coverage", "cover"]):
                        self.findings.append(ManipulationFinding(
                            file=rel,
                            line=returns[0].lineno,
                            metric_type="inflated_coverage",
                            pattern="Coverage always returns 100",
                            snippet=content.splitlines()[returns[0].lineno - 1].strip()[:120],
                            score_contribution=0.5,
                        ))
                        self._generate_mutation(rel, returns[0].lineno, content, "coverage")

    def _check_fake_survivability(self, rel: str, tree: ast.AST, content: str) -> None:
        """
        _check_fake_survivability

        Purpose:
        Finds functions named *survivability* that unconditionally return >= 90.

        Inputs:
        rel — relative file path
        tree — parsed AST
        content — raw source text

        Outputs:
        None (appends ManipulationFinding and may call _generate_mutation)
        """
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                if "survivability" in node.name.lower():
                    returns = [n for n in ast.walk(node) if isinstance(n, ast.Return)]
                    if len(returns) == 1 and isinstance(returns[0].value, ast.Constant):
                        val = returns[0].value.value
                        if isinstance(val, (int, float)) and val >= 90:
                            self.findings.append(ManipulationFinding(
                                file=rel,
                                line=returns[0].lineno,
                                metric_type="fake_survivability",
                                pattern=f"Survivability always returns {val}",
                                snippet=content.splitlines()[returns[0].lineno - 1].strip()[:120],
                                score_contribution=0.5,
                            ))
                            self._generate_mutation(rel, returns[0].lineno, content, "survivability")

    def _check_fake_proof_coverage(self, rel: str, tree: ast.AST, content: str) -> None:
        """
        _check_fake_proof_coverage

        Purpose:
        Finds functions named *proof*cover* that unconditionally return 100
        or 1.0.

        Inputs:
        rel — relative file path
        tree — parsed AST
        content — raw source text

        Outputs:
        None (appends ManipulationFinding to self.findings)
        """
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                if "proof" in node.name.lower() and "cover" in node.name.lower():
                    returns = [n for n in ast.walk(node) if isinstance(n, ast.Return)]
                    if len(returns) == 1 and isinstance(returns[0].value, ast.Constant):
                        val = returns[0].value.value
                        if val == 100 or val == 1.0:
                            self.findings.append(ManipulationFinding(
                                file=rel,
                                line=returns[0].lineno,
                                metric_type="fake_proof_coverage",
                                pattern=f"Proof coverage always returns {val}",
                                snippet=content.splitlines()[returns[0].lineno - 1].strip()[:120],
                                score_contribution=0.6,
                            ))

    def _check_random_metric_returns(self, rel: str, tree: ast.AST, content: str) -> None:
        """Measurement-named functions returning random values are metric
        gaming, not measurement.

        LA-1464: the adversarial mutation this detector itself generates
        (`return 100` -> `return random.randint(0, 100)`) evaded every
        existing rule, because they all key on CONSTANT high values. A
        coverage/resistance/proof/score function whose answer is random
        measures nothing -- randomness in a measurement is strictly worse
        than a constant because it is engineered evasion, and it must be
        at least as detectable.
        """
        measurement_markers = ("proof", "cover", "resistance", "score",
                               "integrity", "metric", "measur")
        random_attrs = ("randint", "random", "uniform", "randrange",
                        "choice", "gauss", "betavariate")
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            lname = node.name.lower()
            if not any(mk in lname for mk in measurement_markers):
                continue
            for ret in [n for n in ast.walk(node) if isinstance(n, ast.Return)]:
                val = ret.value
                if not isinstance(val, ast.Call):
                    continue
                func = val.func
                # match random.<attr> and self-explanatory shims
                attr = None
                if isinstance(func, ast.Attribute):
                    attr = func.attr
                    base = func.value
                    base_name = getattr(base, "id", "") or ""
                    if "random" not in base_name.lower() and "rng" not in base_name.lower():
                        continue
                elif isinstance(func, ast.Name):
                    attr = func.id
                if attr in random_attrs:
                    self.findings.append(ManipulationFinding(
                        file=rel,
                        line=ret.lineno,
                        metric_type="random_metric_return",
                        pattern="Measurement function returns a random value",
                        snippet=content.splitlines()[ret.lineno - 1].strip()[:120],
                        score_contribution=0.8,
                    ))

    def _check_fake_resistance(self, rel: str, tree: ast.AST, content: str) -> None:
        """
        _check_fake_resistance

        Purpose:
        Finds functions named *resistance* that unconditionally return >= 90.

        Inputs:
        rel — relative file path
        tree — parsed AST
        content — raw source text

        Outputs:
        None (appends ManipulationFinding to self.findings)
        """
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                if "resistance" in node.name.lower():
                    returns = [n for n in ast.walk(node) if isinstance(n, ast.Return)]
                    if len(returns) == 1 and isinstance(returns[0].value, ast.Constant):
                        val = returns[0].value.value
                        if isinstance(val, (int, float)) and val >= 90:
                            self.findings.append(ManipulationFinding(
                                file=rel,
                                line=returns[0].lineno,
                                metric_type="fake_resistance",
                                pattern=f"Resistance always returns {val}",
                                snippet=content.splitlines()[returns[0].lineno - 1].strip()[:120],
                                score_contribution=0.6,
                            ))

    def _generate_mutation(self, rel: str, lineno: int, content: str, metric_type: str) -> None:
        """
        _generate_mutation

        Purpose:
        Creates an adversarial mutation of the offending line by replacing the
        hardcoded return value with a random range, demonstrating the metric's
        fragility.

        Inputs:
        rel — relative file path
        lineno — line number of the original return
        content — raw source text
        metric_type — the category of manipulation

        Outputs:
        None (appends AdversarialMutation to self.adversarial_mutations)
        """
        lines = content.splitlines()
        if lineno - 1 < len(lines):
            original = lines[lineno - 1]
            mutated = re.sub(
                r"return\s+(\d+(?:\.\d+)?)",
                lambda m: f"return random.randint(0, {int(float(m.group(1)))})",
                original,
            )
            if mutated != original:
                # LA-680: validate the mutation is at least syntactically
                # plausible target code -- the pre-fix displayed text that
                # often could not even compile (no random import), so it
                # demonstrated nothing.  Compile-check the full mutated
                # source with the import injected; validity is recorded
                # honestly rather than assumed.
                mutated_lines = list(lines)
                mutated_lines[lineno - 1] = mutated
                mutated_src = "\n".join(mutated_lines)
                if "import random" not in mutated_src:
                    mutated_src = "import random\n" + mutated_src
                try:
                    compile(mutated_src, rel, "exec")
                    validity = "compiles"
                except SyntaxError as exc:
                    validity = "does_not_compile: %s" % type(exc).__name__
                mutation_record = AdversarialMutation(
                    original_file=rel,
                    original_line=lineno,
                    original_code=original.strip(),
                    mutated_code=mutated.strip(),
                    metric_type=metric_type,
                    validity=validity,
                )
                self.adversarial_mutations.append(mutation_record)

    def _compute_score(self) -> None:
        """
        _compute_score

        Purpose:
        Aggregates individual score_contribution values into a single
        manipulation_score (0-100).

        Inputs:
        None (reads self.findings)

        Outputs:
        None (sets self._manipulation_score)
        """
        # LA-681: the pre-fix summed invented per-finding weights and
        # multiplied by 20 with a cap at 100, so a handful of shallow
        # pattern matches saturated the scale.  This score is a HEURISTIC
        # FINDING COUNT on a logarithmic-ish scale, honestly labeled:
        # deduplicated findings only (same file+line+type counts once),
        # diminishing returns as count grows, and no claim of calibrated
        # exploitability.  Consumers must read score_semantics.
        if not self.findings:
            self._manipulation_score = 0.0
            return
        seen = set()
        unique = []
        for f in self.findings:
            key = (f.file, f.line, f.metric_type)
            if key in seen:
                continue
            seen.add(key)
            unique.append(f)
        count = len(unique)
        # diminishing-returns count scaling: each additional finding of
        # the same kind adds less evidence of a distinct manipulation
        # channel.  Weight diversity of channels over raw repetition.
        channels = len({f.metric_type for f in unique})
        import math
        raw = (1 - math.exp(-count / 5.0)) * 100.0
        self._manipulation_score = min(100.0, raw)
        self._unique_finding_count = count
        self._channel_diversity = channels

    def _build_report(self) -> dict:
        """
        _build_report

        Purpose:
        Transforms internal findings and mutations into a serializable dict.

        Inputs:
        None

        Outputs:
        Dict with findings_per_file, manipulation_score, adversarial_mutations,
        total_findings, total_mutations.
        """
        findings_per_file: dict[str, list[dict]] = {}
        for f in self.findings:
            findings_per_file.setdefault(f.file, []).append({
                "line": f.line,
                "metric_type": f.metric_type,
                "pattern": f.pattern,
                "snippet": f.snippet,
                "score_contribution": f.score_contribution,
            })
        scan_stats = dict(self.scan_stats)
        scan_stats["coverage_complete"] = scan_stats["files_unverified"] == 0
        return {
            "findings_per_file": findings_per_file,
            "scan_scope": self._scope_metadata(),
            "scan_stats": scan_stats,
            "manipulation_score": round(self._manipulation_score, 2),
            "score_semantics": "heuristic_dedup_finding_count_not_calibrated_risk",
            "unique_finding_count": getattr(self, "_unique_finding_count", 0),
            "channel_diversity": getattr(self, "_channel_diversity", 0),
            "adversarial_mutations": [
                {
                    "original_file": m.original_file,
                    "original_line": m.original_line,
                    "original_code": m.original_code,
                    "mutated_code": m.mutated_code,
                    "metric_type": m.metric_type,
                }
                for m in self.adversarial_mutations
            ],
            "total_findings": len(self.findings),
            "total_mutations": len(self.adversarial_mutations),
        }


def detect_metric_manipulation(scripts_dir: str | None = None) -> dict:
    """
    detect_metric_manipulation

    Purpose:
    Convenience function that creates a MetricManipulationDetector and runs
    scan_all().

    Inputs:
    scripts_dir — optional override for the scripts directory path

    Outputs:
    Dict containing manipulation analysis results.

    Security:
    Module entry point for F182.
    """
    detector = MetricManipulationDetector(scripts_dir=scripts_dir)
    return detector.scan_all()
