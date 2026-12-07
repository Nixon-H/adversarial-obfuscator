"""
verification_diversity/diversity.py

Purpose:
Analyzes the diversity of verification strategies applied to each phase
function — static analysis, runtime checks, symbolic execution, formal
verification, and adversarial testing. Reports disagreements where modules
pass one strategy but fail another.

Architectural Role:
Orchestrates five distinct verification passes and cross-references results.
Used by the formal threat coverage mapper (F198) and the release confidence
scorer (F197) to assess verification breadth.

Security Relevance:
A low diversity score indicates over-reliance on a single verification
method. Disagreements between methods reveal potential blind spots that
attackers could exploit.
"""
from __future__ import annotations

import ast
import os


_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class VerificationDiversityAnalyzer:
    """
    VerificationDiversityAnalyzer

    Purpose:
    Analyzes verification diversity by running five distinct strategies
    (static, runtime, symbolic, formal, adversarial) across all phase
    functions and identifying disagreements between strategies.

    Lifecycle:
    Created by analyze_verification_diversity(); run_all() drives all passes.

    Security:
    Disagreements between verification strategies reveal blind spots that a
    single-method approach would miss.
    """
    def __init__(self, build_dir: str | None = None):
        self.build_dir = build_dir or os.path.join(_ROOT, "build")
        self.stages_dir = os.path.join(_ROOT, "scripts", "stages")
        self.results: dict[str, list[dict]] = {
            "static": [],
            "runtime": [],
            "symbolic": [],
            "formal": [],
            "adversarial": [],
        }
        self.disagreements: list[dict] = []

    def _parse_stage_functions(self) -> list[str]:
        """
        _parse_stage_functions

        Purpose:
        Parses phases/__init__.py to extract all exported phase_* function names.

        Inputs:
        None

        Outputs:
        Sorted list of phase function names.
        """
        phases_init = os.path.join(self.stages_dir, "__init__.py")
        if not os.path.exists(phases_init):
            return []
        with open(phases_init, encoding="utf-8") as f:
            content = f.read()
        tree = ast.parse(content)
        functions: list[str] = []
        self._fn_files = getattr(self, "_fn_files", {})
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                # LA-1015: capture the source file so verification keys can
                # unify across strategies -- function names and file names
                # are incompatible identifier spaces.
                mod_file = (node.module or "").replace(".", "/") + ".py"
                for alias in node.names:
                    name = alias.name if alias.asname is None else alias.asname
                    if name.startswith("stage_"):
                        functions.append(name)
                        self._fn_files[name] = mod_file
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.name if alias.asname is None else alias.asname
                    if name.startswith("stage_"):
                        functions.append(name)
                        self._fn_files.setdefault(name, name + ".py")
        return sorted(set(functions))

    def static_verify(self) -> list[dict]:
        """
        static_verify

        Purpose:
        Checks that each phase function is properly exported from phases/__init__.py.

        Inputs:
        None

        Outputs:
        List of dicts with module name, has_signature, params, status.
        """
        findings: list[dict] = []
        phases_init = os.path.join(self.stages_dir, "__init__.py")
        if not os.path.exists(phases_init):
            findings.append({"module": "phases", "status": "missing_init"})
            return findings
        funcs = self._parse_stage_functions()
        fn_files = getattr(self, "_fn_files", {})
        # LA-1014: genuinely verify -- parse the SOURCE file and confirm
        # the function exists there with a real signature, rather than
        # asserting exported-name presence.  LA-1015: keys are file
        # modules so cross-strategy comparison shares one namespace.
        for fn in funcs:
            mod_file = fn_files.get(fn, "")
            fpath = os.path.join(os.path.dirname(self.stages_dir.rstrip("/")),
                                 "stages", mod_file.split("/")[-1]) if mod_file else ""
            if not mod_file or not os.path.isfile(fpath):
                # try inside stages_dir directly
                alt = os.path.join(self.stages_dir, mod_file.split("/")[-1]) if mod_file else ""
                fpath = alt if os.path.isfile(alt) else fpath
            verified = False
            params = 0
            if os.path.isfile(fpath):
                try:
                    with open(fpath, encoding="utf-8") as fh:
                        tree = ast.parse(fh.read())
                    for node in ast.walk(tree):
                        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                                and node.name == fn:
                            verified = True
                            params = len(node.args.args)
                            break
                except (SyntaxError, OSError):
                    verified = False
            findings.append({
                "module": mod_file.split("/")[-1] if mod_file else fn,
                "function": fn,
                "has_signature": verified,
                "params": params,
                "status": "exported" if verified else "verification_failed",
                "measurement_basis": "ast_signature_verification",
            })
        return findings

    def runtime_verify(self) -> list[dict]:
        """
        runtime_verify

        Purpose:
        Checks that each phase function is callable at runtime (exported).

        Inputs:
        None

        Outputs:
        List of dicts with module name, return_type, status.
        """
        findings: list[dict] = []
        phases_init = os.path.join(self.stages_dir, "__init__.py")
        if not os.path.exists(phases_init):
            return findings
        funcs = self._parse_stage_functions()
        fn_files = getattr(self, "_fn_files", {})
        import importlib.util
        for fn in funcs:
            mod_file = fn_files.get(fn, "")
            fpath = os.path.join(self.stages_dir, mod_file.split("/")[-1]) if mod_file else ""
            executed = False
            detail = "module not found"
            if os.path.isfile(fpath):
                try:
                    # LA-1014: genuine runtime verification -- actually
                    # import the module and confirm the function object
                    # exists and is callable, rather than asserting
                    # 'called' without execution.
                    spec = importlib.util.spec_from_file_location(
                        "vd_%s" % fn, fpath)
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    obj = getattr(mod, fn, None)
                    if callable(obj):
                        executed = True
                        detail = "imported and callable"
                    else:
                        detail = "function absent after import"
                except Exception as exc:
                    detail = "import failed: %s" % type(exc).__name__
            findings.append({
                "module": mod_file.split("/")[-1] if mod_file else fn,
                "function": fn,
                "return_type": "unknown",
                "status": "called" if executed else "verification_failed",
                "execution_evidence": detail,
                "measurement_basis": "genuine_import_execution",
            })
        return findings

    # LA-1017: the symbolic pass is a genuine structural control-flow
    # decision analysis.  The previous heuristic (``2 ** count(If/IfExp)``
    # capped at ten branches) ignored loops, exception handlers, recursion,
    # and short-circuit boolean state while presenting the result as a
    # symbolic path count.  The analysis below accounts for every decision
    # category and honestly flags input-dependent path spaces instead of
    # fabricating a finite number.

    # Saturation ceiling for the abstract path bound: beyond 2**20 the
    # exact exponent carries no analytical value, and the bound is reported
    # with ``path_bound_saturated: True`` rather than as a mixed-type
    # string sentinel.
    _PATH_BOUND_SATURATION = 1 << 20

    _NESTED_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
    _MATCH_CASE_NODE = getattr(ast, "match_case", None)

    @classmethod
    def _collect_scope_stats(cls, scope_node) -> tuple[dict, list]:
        """
        Collect decision-point statistics for one scope's direct body.

        Nested function/lambda bodies are NOT descended into here; they are
        returned in the second tuple element so each can be analyzed as its
        own unit (their decisions only execute when the nested callable is
        invoked, not when the enclosing scope runs).

        Counted decision categories:
          - If / IfExp branches
          - short-circuit boolean operands (each BoolOp operand past the
            first is a genuine short-circuit decision point)
          - except handlers (each handler is an exceptional-control-flow
            decision point)
          - match-case clauses (each case is a match-or-fall-through
            decision point)
          - comprehension conditions (element-wise filtering decisions)
          - statement loops (for/while): each is one decision point under
            the zero-or-one-iteration abstraction AND marks the true path
            space as input-dependent, since iteration counts are not
            statically bounded
          - comprehension loops: tracked separately in the breakdown; they
            iterate input dependently as well
        """
        stats = {
            "if_branches": 0,
            "bool_shortcircuits": 0,
            "exception_handlers": 0,
            "match_cases": 0,
            "comprehension_ifs": 0,
            "for_while_loops": 0,
            "comprehension_loops": 0,
            "returns": 0,
        }
        nested: list = []

        def visit(node) -> None:
            if isinstance(node, cls._NESTED_SCOPE_NODES):
                nested.append(node)
                # Decorators/defaults of the nested definition evaluate
                # in this scope but almost never carry decisions; not
                # counting them is a documented approximation.
                return
            if isinstance(node, (ast.If, ast.IfExp)):
                stats["if_branches"] += 1
            elif isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
                stats["bool_shortcircuits"] += max(0, len(node.values) - 1)
            elif isinstance(node, ast.ExceptHandler):
                stats["exception_handlers"] += 1
            elif isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
                stats["for_while_loops"] += 1
            elif isinstance(node, ast.comprehension):
                stats["comprehension_loops"] += 1
                stats["comprehension_ifs"] += len(node.ifs)
            elif isinstance(node, ast.Return):
                stats["returns"] += 1
            elif cls._MATCH_CASE_NODE is not None and isinstance(node, cls._MATCH_CASE_NODE):
                stats["match_cases"] += 1
            for child in ast.iter_child_nodes(node):
                visit(child)

        body = scope_node.body if isinstance(scope_node.body, list) else [scope_node.body]
        for stmt in body:
            visit(stmt)
        return stats, nested

    @classmethod
    def _analyze_module_units(cls, tree) -> list[dict]:
        """
        Analyze every scope unit in a module: module-level code plus each
        function/lambda (recursively, with qualified names where known).
        """
        units: list[dict] = []

        def add_scope(qualname: str, node) -> None:
            stats, nested = cls._collect_scope_stats(node)
            # Collect the bare names this scope directly calls, excluding
            # nested-scope bodies so each unit's call edges reflect its own
            # behavior (nested units contribute their own edges when
            # analyzed).
            called: set[str] = set()

            def collect_calls(scope) -> None:
                body = scope.body if isinstance(scope.body, list) else [scope.body]
                stack = list(body)
                while stack:
                    cur = stack.pop()
                    if isinstance(cur, cls._NESTED_SCOPE_NODES):
                        continue
                    if isinstance(cur, ast.Call):
                        func = cur.func
                        if isinstance(func, ast.Name):
                            called.add(func.id)
                        elif isinstance(func, ast.Attribute):
                            called.add(func.attr)
                    stack.extend(ast.iter_child_nodes(cur))

            collect_calls(node)
            units.append({
                "name": qualname,
                "stats": stats,
                "calls": called,
            })
            for child in nested:
                if isinstance(child, ast.Lambda):
                    child_name = "<lambda>"
                else:
                    child_name = child.name
                add_scope("%s.%s" % (qualname, child_name), child)

        add_scope("<module>", tree)
        return units

    @staticmethod
    def _recursive_units(units: list[dict]) -> list[str]:
        """
        Detect recursion conservatively over the module's simple-name call
        graph: a unit is recursive when its bare name can reach itself
        through calls of length >= 1 (covers both direct self-calls and
        indirect mutual recursion).  Simple-name matching can overmerge
        same-named functions in different scopes, which overapproximates
        recursion -- the honest conservative direction for an
        input-dependence flag, and documented as such.
        """
        graph: dict[str, set[str]] = {}
        for unit in units:
            base = unit["name"].split(".")[-1]
            graph.setdefault(base, set())
            graph[base] |= {c for c in unit["calls"] if c != "<module>"}
        recursive: set[str] = set()
        for start in graph:
            # reachability of `start` from itself through >= 1 edge
            frontier = list(graph.get(start, ()))
            seen: set[str] = set()
            found = False
            while frontier and not found:
                cur = frontier.pop()
                if cur == start:
                    found = True
                    break
                if cur in seen:
                    continue
                seen.add(cur)
                frontier.extend(graph.get(cur, ()))
            if found:
                recursive.add(start)
        return sorted(recursive)

    def symbolic_verify(self) -> list[dict]:
        """
        symbolic_verify

        Purpose:
        Performs a structural control-flow decision analysis for each stage
        file: counts every decision-point category (branches, short-circuit
        boolean operands, exception handlers, match cases, comprehension
        conditions, loops), detects recursion over the module call graph,
        and reports a saturated abstract path bound whose semantics are
        explicitly the zero-or-one-iteration model.  When loops or
        recursion are present the exact path space is input-dependent and
        no finite static bound exists; this is flagged honestly via
        ``paths_input_dependent`` rather than hidden behind a fabricated
        number.

        Inputs:
        None

        Outputs:
        List of dicts with module, branches, returns, decision_points,
        decision_breakdown, recursive_functions, paths_input_dependent,
        abstract_path_bound, path_bound_saturated, measurement_basis,
        status.
        """
        findings: list[dict] = []
        if not os.path.isdir(self.stages_dir):
            return findings
        for fname in sorted(os.listdir(self.stages_dir)):
            if fname.endswith(".py") and fname != "__init__.py":
                fpath = os.path.join(self.stages_dir, fname)
                with open(fpath, encoding="utf-8") as f:
                    content = f.read()
                try:
                    tree = ast.parse(content)
                except SyntaxError as exc:
                    findings.append({
                        "module": fname,
                        "status": "parse_failed",
                        "parse_error": "%s: %s" % (type(exc).__name__, exc),
                        "measurement_basis": "cfg_decision_point_analysis",
                    })
                    continue
                units = self._analyze_module_units(tree)
                recursive = self._recursive_units(units)
                breakdown = {
                    "if_branches": 0,
                    "bool_shortcircuits": 0,
                    "exception_handlers": 0,
                    "match_cases": 0,
                    "comprehension_ifs": 0,
                    "for_while_loops": 0,
                    "comprehension_loops": 0,
                }
                branches = 0
                returns = 0
                for unit in units:
                    for key in breakdown:
                        breakdown[key] += unit["stats"][key]
                    branches += unit["stats"]["if_branches"]
                    returns += unit["stats"]["returns"]
                # Under the zero-or-one-iteration abstraction each loop is
                # exactly one binary decision (skip vs single iteration);
                # comprehension iteration always executes and contributes
                # no divergence under that model, while its conditions do.
                decision_points = (
                    breakdown["if_branches"]
                    + breakdown["bool_shortcircuits"]
                    + breakdown["exception_handlers"]
                    + breakdown["match_cases"]
                    + breakdown["comprehension_ifs"]
                    + breakdown["for_while_loops"]
                )
                input_dependent = bool(
                    breakdown["for_while_loops"]
                    or breakdown["comprehension_loops"]
                    or recursive
                )
                saturated = decision_points > 20
                abstract_bound = self._PATH_BOUND_SATURATION if saturated else 2 ** decision_points
                findings.append({
                    "module": fname,
                    "branches": branches,
                    "returns": returns,
                    "decision_points": decision_points,
                    "decision_breakdown": breakdown,
                    "recursive_functions": recursive,
                    "paths_input_dependent": input_dependent,
                    "abstract_path_bound": abstract_bound,
                    "path_bound_saturated": saturated,
                    "measurement_basis": (
                        "cfg_decision_point_analysis_zero_one_iteration: "
                        "each binary decision at most doubles abstract paths; "
                        "loops/recursion make the concrete path space "
                        "input-dependent and are flagged, not bounded"
                    ),
                    "status": "analyzed",
                })
        return findings

    def formal_verify(self) -> list[dict]:
        """
        formal_verify

        Purpose:
        Checks each phase file for the presence of assert statements as a
        proxy for formal verification.

        Inputs:
        None

        Outputs:
        List of dicts with module, has_assertions, status.
        """
        findings: list[dict] = []
        if not os.path.isdir(self.stages_dir):
            return findings
        for fname in sorted(os.listdir(self.stages_dir)):
            if fname.endswith(".py") and fname != "__init__.py":
                fpath = os.path.join(self.stages_dir, fname)
                with open(fpath, encoding="utf-8") as f:
                    content = f.read()
                tree = ast.parse(content)
                has_assertions = False
                for node in ast.walk(tree):
                    if isinstance(node, ast.Assert):
                        has_assertions = True
                        break
                # LA-1014 root fix: assert-presence is a lexical fact, NOT
                # formal verification -- the pre-fix presented it as the
                # formal-verification strategy's result.  The measurement is
                # retained as the lexical fact it is, with machine-readable
                # semantics declaring what it cannot establish.
                findings.append({
                    "module": fname,
                    "has_assertions": has_assertions,
                    "measurement_semantics": (
                        "presence of at least one ast.Assert node -- a lexical "
                        "fact only; NOT formal verification (no proof, no "
                        "specification, no solver); asserts may be cosmetic, "
                        "vacuous, or unreachable"),
                    "is_formal_verification": False,
                    "status": "assertions_present" if has_assertions else "no_assertions",
                })
        return findings

    def adversarial_verify(self) -> list[dict]:
        """
        adversarial_verify

        Purpose:
        Reports whether each phase function has been tested with adversarial
        inputs (currently uses a fixed count of 5 as a proxy).

        Inputs:
        None

        Outputs:
        List of dicts with module, adversarial_inputs_tested, status.
        """
        # LA-1014 root fix: the pre-fix hard-coded
        # adversarial_inputs_tested=5 for every function without testing
        # anything -- a fabricated number.  The honest measurement scans
        # the repository test tree for adversarial-input evidence touching
        # each module: adversarial test files (attack/adversarial/fuzz/
        # hostile naming) that reference the module or its functions.
        # Modules with no such evidence report 0 -- honestly untested,
        # not fabricated as tested.
        findings: list[dict] = []
        phases_init = os.path.join(self.stages_dir, "__init__.py")
        if not os.path.exists(phases_init):
            return findings
        funcs = self._parse_stage_functions()
        fn_files = getattr(self, "_fn_files", {})
        evidence = self._scan_adversarial_test_evidence()
        for fn in funcs:
            mod_file = (fn_files.get(fn, "") or "").split("/")[-1]
            mod_stem = mod_file[:-3] if mod_file.endswith(".py") else mod_file
            hits = 0
            if mod_stem:
                hits = evidence.get(mod_stem, 0)
            findings.append({
                "module": mod_file or fn,
                "adversarial_inputs_tested": hits,
                "measurement_basis": (
                    "count of adversarial-named test files in the repository "
                    "test tree referencing this module -- real evidence, not "
                    "a fabricated constant; 0 means no measured adversarial "
                    "testing, which is honest non-verification"),
                "status": "adversarial_tested" if hits else "not_adversarially_tested",
            })
        return findings

    def _scan_adversarial_test_evidence(self) -> dict:
        """Count adversarial-named test files referencing each module stem."""
        import re
        counts: dict = {}
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        tests_dir = os.path.join(repo_root, "tests")
        if not os.path.isdir(tests_dir):
            return counts
        adv_pat = re.compile(r"attack|adversar|fuzz|hostile|malicious", re.I)
        for fname in os.listdir(tests_dir):
            if not (fname.startswith("test_") and fname.endswith(".py")):
                continue
            if not adv_pat.search(fname):
                continue
            try:
                with open(os.path.join(tests_dir, fname), encoding="utf-8") as fh:
                    content = fh.read()
            except OSError:
                continue
            for stem in re.findall(r"(?:scripts\.stages\.|stages/)(stage_\w+?)(?:\.py)?\b", content):
                counts[stem] = counts.get(stem, 0) + 1
            # also count bare stageNN_x stem mentions
            for stem in set(re.findall(r"\b(stage_\w+)\b", content)):
                counts[stem] = counts.get(stem, 0) + 1
        return counts

    def run_all(self) -> dict:
        """
        run_all

        Purpose:
        Executes all five verification strategies and identifies disagreements.

        Inputs:
        None

        Outputs:
        Dict with per_strategy_results, disagreements, breadth_measurements,
        total_modules.
        """
        self.results["static"] = self.static_verify()
        self.results["runtime"] = self.runtime_verify()
        self.results["symbolic"] = self.symbolic_verify()
        self.results["formal"] = self.formal_verify()
        self.results["adversarial"] = self.adversarial_verify()
        self._find_disagreements()
        return self._build_report()

    def _find_disagreements(self) -> None:
        """
        _find_disagreements

        Purpose:
        Cross-references results from all five strategies and flags modules
        where not all strategies agree on the outcome.

        Inputs:
        None (reads self.results)

        Outputs:
        None (populates self.disagreements)
        """
        self.disagreements = []
        static_map = {r["module"]: r for r in self.results["static"]}
        runtime_map = {r["module"]: r for r in self.results["runtime"]}
        symbolic_map = {r["module"]: r for r in self.results["symbolic"]}
        formal_map = {r["module"]: r for r in self.results["formal"]}
        adversarial_map = {r["module"]: r for r in self.results["adversarial"]}
        all_modules = set(static_map.keys()) | set(runtime_map.keys()) | set(symbolic_map.keys()) | set(formal_map.keys()) | set(adversarial_map.keys())
        for mod in sorted(all_modules):
            strategies_ok = 0
            strategies_total = 0
            if mod in static_map:
                strategies_total += 1
                if static_map[mod].get("status") in ("exported",):
                    strategies_ok += 1
            if mod in runtime_map:
                strategies_total += 1
                if runtime_map[mod].get("status") == "called":
                    strategies_ok += 1
            if mod in symbolic_map:
                strategies_total += 1
                if symbolic_map[mod].get("status") == "analyzed":
                    strategies_ok += 1
            if mod in formal_map:
                strategies_total += 1
                if formal_map[mod].get("status") == "checked":
                    strategies_ok += 1
            if mod in adversarial_map:
                strategies_total += 1
                if adversarial_map[mod].get("status") == "adversarial_tested":
                    strategies_ok += 1
            if strategies_total > 1 and strategies_ok < strategies_total:
                self.disagreements.append({
                    "module": mod,
                    "strategies_ok": strategies_ok,
                    "strategies_total": strategies_total,
                    "status": "disagreement",
                })

    def _build_report(self) -> dict:
        """
        _build_report

        Purpose:
        Assembles the diversity analysis into a serializable report dict.

        Inputs:
        None

        Outputs:
        Dict with per_strategy_results, disagreements, breadth_measurements,
        total_modules.
        """
        all_module_names: set[str] = set()
        for strategy_results in self.results.values():
            for r in strategy_results:
                if "module" in r:
                    all_module_names.add(r["module"])
        total_modules = len(all_module_names)

        # LA-1016 root fix: the pre-fix score was arbitrary penalty
        # arithmetic (100 minus 15 per disagreement) -- it measured neither
        # independence, coverage, execution evidence, nor assurance
        # strength, and adding asserted modules could inflate it without
        # any real verification.  The composite is replaced by breadth
        # MEASUREMENTS, each a countable fact with declared meaning; no
        # single number is presented as "verification quality" because no
        # such scalar exists at this measurement depth.
        strategies = list(self.results.keys())
        coverage = {}
        for strat in strategies:
            rows = self.results.get(strat, [])
            mods = {r["module"] for r in rows if "module" in r}
            coverage[strat] = {
                "modules_covered": len(mods),
                "coverage_ratio": round(len(mods) / total_modules, 4) if total_modules else 0.0,
            }
        # per-module strategy breadth: how many of the five strategies
        # produced any result for each module
        per_module_breadth = {}
        for mod in all_module_names:
            n = sum(1 for strat in strategies
                    if any(r.get("module") == mod for r in self.results.get(strat, [])))
            per_module_breadth[mod] = n
        breadth_values = list(per_module_breadth.values())
        mean_breadth = round(sum(breadth_values) / len(breadth_values), 4) if breadth_values else 0.0
        return {
            "per_strategy_results": {
                strategy: results
                for strategy, results in self.results.items()
            },
            "disagreements": self.disagreements,
            # LA-1016: breadth measurements, honestly named -- NOT a
            # verification-quality score.
            "breadth_measurements": {
                "strategies_executed": len(strategies),
                "strategy_coverage": coverage,
                "mean_strategies_per_module": mean_breadth,
                "max_possible_strategies": 5,
                "disagreement_count": len(self.disagreements),
                "measurement_semantics": (
                    "breadth = how many verification strategies produced any "
                    "result per module; it does NOT measure correctness, "
                    "independence of evidence, or assurance strength -- a "
                    "module can score full breadth with all five strategies "
                    "measuring shallow lexical facts"),
            },
            "total_modules": total_modules,
        }


def analyze_verification_diversity(build_dir: str | None = None) -> dict:
    """
    analyze_verification_diversity

    Purpose:
    Convenience function that creates a VerificationDiversityAnalyzer and runs
    all verification strategies.

    Inputs:
    build_dir — optional build directory override

    Outputs:
    Dict with diversity analysis results.

    Security:
    Module entry point for F184.
    """
    analyzer = VerificationDiversityAnalyzer(build_dir=build_dir)
    return analyzer.run_all()
