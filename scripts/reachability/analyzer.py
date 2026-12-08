"""
reachability/analyzer.py — Reachability Analysis engine (F169)

Purpose:
    For each feature in the feature map, traces CLI flags through build.py AST,
    resolves import chains via importlib, discovers runtime files and test
    files, and produces a FeatureReachability status (REACHABLE / PARTIAL /
    UNREACHABLE).

Architectural Role:
    Core analysis engine called by reachability/__init__.py. Consumed by the
    Self-Audit Agent (F180) and the Reality Score (F167) to detect wiring gaps.

Security Relevance:
    Identifies features that exist in documentation but are unreachable from
    the pipeline, preventing blind spots in the protection surface.
"""

from __future__ import annotations

import ast
import importlib
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)

from scripts.reachability.feature_map import ALL_FEATURES
from scripts.reachability.feature_map import control_polarity


class ReachabilityStatus(Enum):
    """Enumeration of reachability states for a feature."""
    REACHABLE = "REACHABLE"
    PARTIALLY_REACHABLE = "PARTIALLY_REACHABLE"
    UNREACHABLE = "UNREACHABLE"


@dataclass
class FeatureReachability:
    """Per-feature reachability analysis result.

    Attributes:
        feature_name: Name of the feature from the feature map.
        status: REACHABLE, PARTIALLY_REACHABLE, or UNREACHABLE.
        cli_flag_found: Whether the CLI flag was found in build.py.
        cli_flag_path: Line references where the CLI flag appears.
        stage_found: Whether the phase function was found in build.py.
        stage_path: File:line where the phase call appears.
        import_chain: Module-resolution chain from importlib.
        implementation_found: Whether the implementation module was resolved.
        implementation_path: Resolved filesystem path of the implementation.
        runtime_paths: Discovered runtime source files for this feature.
        test_files: Discovered test files for this feature.
        missing_links: Human-readable descriptions of what is missing.
    """

    feature_name: str
    status: ReachabilityStatus
    cli_flag_found: bool
    cli_flag_path: List[str] = field(default_factory=list)
    stage_found: bool = False
    stage_path: Optional[str] = None
    import_chain: List[str] = field(default_factory=list)
    implementation_found: bool = False
    implementation_path: Optional[str] = None
    runtime_paths: List[str] = field(default_factory=list)
    test_files: List[str] = field(default_factory=list)
    missing_links: List[str] = field(default_factory=list)
    archived: bool = False


@dataclass
class ReachabilityReport:
    """Aggregate report over all features in the feature map.

    Attributes:
        features: Mapping from feature name to FeatureReachability.
        reachable_count / partially_reachable_count / unreachable_count: Counts.
        total_features: Total number of features analysed.
        timestamp: ISO-8601 generation timestamp.
    """

    features: Dict[str, FeatureReachability]
    reachable_count: int
    partially_reachable_count: int
    unreachable_count: int
    total_features: int
    timestamp: str
    archived_count: int = 0
    _registry_check: dict = None  # type: ignore[assignment]

    def __post_init__(self):
        if self._registry_check is None:
            try:
                import os as _os
                from scripts.reachability.feature_map import check_registry_completeness
                root = _os.path.dirname(_os.path.dirname(_os.path.dirname(
                    _os.path.abspath(__file__))))
                self._registry_check = check_registry_completeness(root)
            except Exception as exc:  # audit failure must not kill reports
                self._registry_check = {"error": str(exc), "complete": None}

    def to_dict(self) -> dict:
        """Serialize the report to a plain dict suitable for JSON export."""
        return {
            # LA-784: reachability verdicts here are TEXTUAL-PRESENCE
            # evidence -- a matching option string, a same-named call
            # anywhere in build.py, an importable module, a similar
            # filename.  None of it establishes that control flow can
            # actually reach the feature on any execution path.  True
            # reachability is interprocedural control-flow analysis,
            # which this analyzer does not perform.
            "measurement_basis": "textual_presence_not_executable_reachability",
            "validated_against_execution": False,
            "registry_completeness": self._registry_check,
            "timestamp": self.timestamp,
            "total_features": self.total_features,
            "reachable_count": self.reachable_count,
            "partially_reachable_count": self.partially_reachable_count,
            "unreachable_count": self.unreachable_count,
            # LA-790: archived features are NOT live protections --
            # they are counted separately and excluded from the live
            # reachability population so coverage metrics reflect only
            # features the current pipeline claims to provide.
            "archived_count": self.archived_count,
            "live_population_note": "counts exclude archived features",
            "features": {
                name: {
                    "feature_name": fr.feature_name,
                    "status": fr.status.value,
                    # LA-791: expose WHAT the CLI evidence is -- a negative
                    # (disable) control proves only a control surface, not
                    # feature execution.  Consumers must not read
                    # cli_flag_found on a negative control as reachability
                    # evidence for the feature itself.
                    "cli_control_polarity": control_polarity(
                        getattr(fr, "cli_flag", "") or ""),
                    "cli_flag_found": fr.cli_flag_found,
                    "cli_flag_path": fr.cli_flag_path,
                    "stage_found": fr.stage_found,
                    "stage_path": fr.stage_path,
                    "import_chain": fr.import_chain,
                    "implementation_found": fr.implementation_found,
                    "implementation_path": fr.implementation_path,
                    "runtime_paths": fr.runtime_paths,
                    "test_files": fr.test_files,
                    "missing_links": fr.missing_links,
                    "archived": fr.archived,
                }
                for name, fr in self.features.items()
            },
        }


class ReachabilityAnalyzer:
    """AST-based reachability analyser for protection features.

    Parses build.py to trace CLI flags and phase calls, resolves module
    imports via importlib, and searches runtime/ and tests/ directories
    for supporting files.
    """

    def __init__(self, build_py_path: Optional[str] = None):
        if build_py_path is None:
            build_py_path = os.path.join(_ROOT, "scripts", "build.py")
        self.build_py_path = build_py_path
        self._build_source: Optional[str] = None
        self._build_tree: Optional[ast.Module] = None
        self._runtime_dir: str = os.path.join(_ROOT, "runtime", "src")
        self._tests_dir: str = os.path.join(_ROOT, "tests")

    def _ensure_build_parsed(self):
        """Ensure build.py has been read and parsed into an AST (lazy-load)."""
        if self._build_source is not None:
            return
        with open(self.build_py_path, encoding="utf-8") as f:
            self._build_source = f.read()
        self._build_tree = ast.parse(self._build_source)

    def _literal_catalog(self, name: str) -> dict:
        """Return a literal dict/tuple assignment from the build.py AST."""
        self._ensure_build_parsed()
        for node in ast.walk(self._build_tree):
            targets = []
            value = None
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
                value = node.value
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
                value = node.value
            if not any(isinstance(t, ast.Name) and t.id == name for t in targets):
                continue
            # ast.literal_eval on the whole assignment collapses the
            # catalog to {} the moment ANY value is a call rather than a
            # literal -- _RESEARCH_PARAMS carries os.path.join(...) for
            # 'diversity-dir', so every parameterised research flag was
            # unresolvable. Membership only needs the KEYS, and keys are
            # string constants regardless of how values are computed.
            if isinstance(value, ast.Dict):
                return {k.value: True for k in value.keys
                        if isinstance(k, ast.Constant)}
            if isinstance(value, (ast.Tuple, ast.List, ast.Set)):
                return {el.value: el.value for el in value.elts
                        if isinstance(el, ast.Constant)}
            try:
                literal = ast.literal_eval(value)
            except (ValueError, TypeError, SyntaxError):
                return {}
            if isinstance(literal, dict):
                return literal
            if isinstance(literal, (tuple, list, set)):
                return {item: item for item in literal}
        return {}

    def _catalog_key_lines(self, catalog_name: str, key: str) -> List[str]:
        """Locate ``key`` in a literal string-keyed build.py catalog."""
        self._ensure_build_parsed()
        paths = []
        for node in ast.walk(self._build_tree):
            if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Dict):
                continue
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if catalog_name not in names:
                continue
            for key_node in node.value.keys:
                if isinstance(key_node, ast.Constant) and key_node.value == key:
                    paths.append(f"build.py:{key_node.lineno or node.lineno}")
        return paths

    def _literal_in_apply_namespaces(self, literal: str) -> Optional[int]:
        """Line number for a string literal inside _apply_build_namespaces."""
        self._ensure_build_parsed()
        for node in ast.walk(self._build_tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name != "_apply_build_namespaces":
                continue
            for child in ast.walk(node):
                if isinstance(child, ast.Constant) and child.value == literal:
                    return child.lineno
        return None

    def _trace_report_namespace(self, namespace: str, item: str) -> List[str]:
        """Resolve ``--verify``/``--research`` names and key=value parameters."""
        catalog_name = {"--verify": "_VERIFY_CATALOG", "--research": "_RESEARCH_CATALOG"}.get(namespace)
        params_name = {"--verify": "_VERIFY_PARAMS", "--research": "_RESEARCH_PARAMS"}.get(namespace)
        if not catalog_name:
            return []
        if "=" in item:
            key = item.split("=", 1)[0].strip().replace("_", "-")
            if key in self._literal_catalog(params_name):
                return self._catalog_key_lines(params_name, key)
            return []
        item = item.strip()
        if item in self._literal_catalog(catalog_name):
            return self._catalog_key_lines(catalog_name, item)
        return []

    def _trace_packaged_value(self, item: str) -> List[str]:
        """Resolve one value of the multi-value ``--package`` option."""
        low = item.strip().lower()
        values = {"all", "everything", "pytoc", "pyinstaller"}
        prefixes = ("pytoc-out=", "python-dll=", "rust-exe=", "cross=")
        if low in values:
            line = self._literal_in_apply_namespaces(low)
            return [f"build.py:{line}"] if line else []
        for prefix in prefixes:
            if low.startswith(prefix):
                line = self._literal_in_apply_namespaces(prefix)
                return [f"build.py:{line}"] if line else []
        return []

    def _trace_transform_value(self, item: str) -> List[str]:
        """Resolve one value of the multi-value ``--transforms`` option."""
        low = item.strip().lower()
        values = {"data", "function-intent", "speculation", "struct"}
        prefixes = ("data-level=", "struct-level=", "seed=")
        if low in values:
            line = self._literal_in_apply_namespaces(low)
            return [f"build.py:{line}"] if line else []
        for prefix in prefixes:
            if low.startswith(prefix):
                line = self._literal_in_apply_namespaces(prefix)
                return [f"build.py:{line}"] if line else []
        return []

    def _trace_exclusion_value(self, item: str) -> List[str]:
        """Resolve one family of the multi-value ``--exclude`` option."""
        low = item.strip().lower()
        if low in {"advanced-protection", "rea"}:
            line = self._literal_in_apply_namespaces(low)
            return [f"build.py:{line}"] if line else []
        if low.startswith("rea."):
            family = low[4:]
            if family in self._literal_catalog("_REA_FAMILIES"):
                line = self._literal_in_apply_namespaces("rea.")
                # The family names are tuple elements, not separate branch
                # literals.  The catalogue line is precise enough evidence.
                return self._catalog_key_lines("_REA_FAMILIES", family) or (
                    [f"build.py:{line}"] if line else [])
            return []
        if low.startswith("transforms."):
            transform = low[len("transforms."):]
            # These keys are the literal keys of the exclusion-to-dest map in
            # _apply_build_namespaces.  Require the literal to exist there so
            # a renamed exclusion cannot keep scoring by accident.
            if self._literal_in_apply_namespaces(transform) is not None:
                return [f"build.py:{self._literal_in_apply_namespaces(transform)}"]
        return []

    def trace_cli_flag(self, flag: str) -> List[str]:
        """Search build.py for the registration that makes ``flag`` reachable.

        The build CLI has three kinds of control surface:

        * direct argparse options (``--payload``, ``--no-cfg-flatten``);
        * staged/multi-value namespaces (``--skip``, ``--verify``,
          ``--research``, ``--package``, ``--transforms``, ``--exclude``);
        * key=value parameters inside the verify/research namespaces.

        Exactness matters: matching a argparse ``dest`` previously made the
        retired positive spellings (for example ``--cfg-flatten``) appear to
        exist because the live disable flag uses ``dest="cfg_flatten"``.
        Direct flags therefore only match literal option strings.

        Returns a list of "build.py:<lineno>" strings for each match.
        """
        self._ensure_build_parsed()
        if not flag:
            return []
        parts = flag.split()
        if len(parts) == 2:
            namespace, item = parts
            if namespace == "--skip":
                return self._trace_skip_stage(item.strip().lower())
            if namespace in {"--verify", "--research"}:
                return self._trace_report_namespace(namespace, item)
            if namespace == "--package":
                return self._trace_packaged_value(item)
            if namespace == "--transforms":
                return self._trace_transform_value(item)
            if namespace == "--exclude":
                return self._trace_exclusion_value(item)
        paths = []
        for node in ast.walk(self._build_tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "add_argument":
                    for arg in node.args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            if arg.value == flag:
                                paths.append(f"build.py:{node.lineno}")
        return paths

    def _trace_skip_stage(self, stage: str) -> List[str]:
        """Resolve ``--skip <stage>`` against build.py's stage handling."""
        if not stage:
            return []
        if stage == "generate-payload-h":
            line = self._literal_in_apply_namespaces(stage)
            return [f"build.py:{line}"] if line else []
        if stage in self._literal_catalog("_SKIP_CATALOG"):
            return self._catalog_key_lines("_SKIP_CATALOG", stage)
        return []

    def trace_stage(self, stage_name: str) -> Optional[str]:
        """Search the build.py AST for calls referencing the given phase name.

        Returns "build.py:<lineno>" if found, None otherwise.
        """
        self._ensure_build_parsed()
        if not stage_name:
            return None
        for node in ast.walk(self._build_tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name) and func.id == stage_name:
                    return f"build.py:{node.lineno}"
                if isinstance(func, ast.Attribute) and func.attr == stage_name:
                    return f"build.py:{node.lineno}"
        return None

    def trace_import_chain(self, module_name: str) -> List[str]:
        """Resolve a dotted module and its imports using importlib + AST.

        The first entry always resolves the exact dotted ``module_name``.
        The previous implementation resolved only its top-level package, so
        ``scripts.stages.definitely_missing`` scored as present whenever the
        ``scripts`` package existed.  Transitive imports are exact dotted
        names as well (including relative imports) and are capped so a large
        standard-library dependency graph cannot make analysis unbounded.
        """
        if not module_name:
            return []

        # LA-785: importlib.util.find_spec() executes parent-package
        # import machinery -- resolving scripts.x.y imports scripts and
        # scripts.x, running their import-time side effects merely to
        # ANALYZE them.  Repo-internal modules are resolved statically
        # on the filesystem instead: dotted name -> path probe, no
        # import machinery ever runs.  Non-repo modules fall back to
        # find_spec with the side-effect scope honestly reported.
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

        def _static_origin(dotted: str):
            """Resolve a dotted module to a filesystem path without
            executing any import machinery.  Returns (origin, error)."""
            parts = dotted.split(".")
            candidates = [
                os.path.join(repo_root, *parts) + ".py",
                os.path.join(repo_root, *parts, "__init__.py"),
            ]
            for cand in candidates:
                if os.path.isfile(cand):
                    return cand, None
            return None, "not found in repo"

        chain = []
        seen = set()
        queue = [module_name]
        max_modules = 32
        while queue and len(seen) < max_modules:
            name = queue.pop(0)
            if name in seen:
                continue
            seen.add(name)
            origin, static_err = _static_origin(name)
            spec = None
            if origin is None:
                try:
                    spec = importlib.util.find_spec(name)
                except Exception as exc:
                    chain.append(f"{name} -> ERROR: {exc}")
                    continue
                if spec is None:
                    chain.append(f"{name} -> NOT FOUND")
                    continue
                origin = spec.origin

            origin_str = origin if origin is not None else "(namespace)"
            chain.append(f"{name} -> {origin_str}")
            if origin is None or not os.path.isfile(origin):
                continue

            try:
                with open(origin, encoding="utf-8") as f:
                    src = f.read()
                tree = ast.parse(src)
            except Exception:
                continue

            # LA-785: statically-resolved modules have no spec -- package
            # context derives from the origin shape instead: __init__.py
            # origins are packages, plain module files are not.
            if spec is not None:
                is_package = bool(spec.submodule_search_locations)
            else:
                is_package = bool(origin and origin.endswith("__init__.py"))
            package_context = name if is_package else name.rpartition(".")[0]
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name not in seen:
                            queue.append(alias.name)
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        relative = "." * node.level + (node.module or "")
                        try:
                            base = importlib.util.resolve_name(relative, package_context)
                        except ImportError:
                            continue
                    else:
                        base = node.module or ""
                    if base and base not in seen:
                        queue.append(base)
        return chain

    def trace_runtime_path(self, feature_name: str) -> List[str]:
        """Find runtime source files (.rs) related to the given feature name.

        Checks the explicit runtime_file entry in ALL_FEATURES first,
        then falls back to a name-similarity search.
        """
        paths = []
        if not os.path.isdir(self._runtime_dir):
            return paths
        feature_info = ALL_FEATURES.get(feature_name, {})
        runtime_file = feature_info.get("runtime_file")
        if runtime_file:
            rpath = os.path.join(self._runtime_dir, runtime_file)
            if os.path.exists(rpath):
                paths.append(rpath)
        else:
            # LA-786: the pre-fix matched filename substrings only -- a
            # file named similarly to the feature counted as runtime
            # evidence without any inspection of whether it implements
            # the feature.  Filename-similar candidates now count only
            # when their CONTENT references the feature name (function
            # names, constants, or comments naming it); pure filename
            # similarity alone is no evidence and is dropped.
            feature_slug = feature_name.replace("_", "")
            for fname in os.listdir(self._runtime_dir):
                if fname.endswith(".rs"):
                    base = fname.replace(".rs", "").replace("_", "").replace("-", "")
                    if feature_slug in base or base in feature_slug:
                        fpath = os.path.join(self._runtime_dir, fname)
                        try:
                            with open(fpath, encoding="utf-8", errors="replace") as fh:
                                content = fh.read()
                        except OSError:
                            continue
                        # content evidence: the feature's snake_case or
                        # squashed spelling appears in the implementation
                        if (feature_name in content
                                or feature_slug in content.replace("_", "").lower()):
                            paths.append(fpath)
        return paths

    def find_test_files(self, feature_name: str) -> List[str]:
        """Find test files (.py) related to the given feature name.

        Checks the explicit test_file entry in ALL_FEATURES first,
        then falls back to a name-similarity search against test_*.py.
        """
        test_files = []
        feature_info = ALL_FEATURES.get(feature_name, {})
        explicit_test = feature_info.get("test_file")
        if explicit_test:
            tpath = os.path.join(self._tests_dir, explicit_test)
            if os.path.exists(tpath):
                test_files.append(tpath)
            return test_files
        feature_slug = feature_name.replace("_", "").lower()
        if os.path.isdir(self._tests_dir):
            for fname in os.listdir(self._tests_dir):
                if fname.endswith(".py") and fname.startswith("test_"):
                    base = fname.replace("test_", "").replace(".py", "").replace("_", "").lower()
                    if feature_slug in base or base in feature_slug:
                        # LA-786: filename similarity is not test
                        # evidence.  A candidate counts only when it
                        # actually contains test functions whose bodies
                        # reference the feature name -- presence of a
                        # file proves nothing about whether tests exist,
                        # pass, or exercise the feature.
                        tpath = os.path.join(self._tests_dir, fname)
                        try:
                            with open(tpath, encoding="utf-8", errors="replace") as fh:
                                tcontent = fh.read()
                            ttree = ast.parse(tcontent)
                        except (OSError, SyntaxError):
                            continue
                        has_real_test = False
                        for tnode in ast.walk(ttree):
                            if isinstance(tnode, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                                    and tnode.name.startswith("test_"):
                                body_src = ast.unparse(tnode) if hasattr(ast, "unparse") else ""
                                if feature_name in body_src or feature_slug in body_src.replace("_", "").lower():
                                    has_real_test = True
                                    break
                        if has_real_test:
                            test_files.append(tpath)
        return test_files

    def analyze_feature(
        self,
        feature_name: str,
        cli_flag: Optional[str] = None,
        stage_name: Optional[str] = None,
        implementation_module: Optional[str] = None,
    ) -> FeatureReachability:
        """Analyse reachability for a single feature across all dimensions.

        Traces CLI flag, phase call, import chain, runtime paths, and test
        files. Sets status to REACHABLE / PARTIALLY_REACHABLE / UNREACHABLE
        based on which links are present.
        """
        feature_info = ALL_FEATURES.get(feature_name, {})
        is_archived = bool(feature_info.get("archived", False))
        if cli_flag is None:
            cli_flag = feature_info.get("cli_flag")
        if stage_name is None:
            stage_name = feature_info.get("stage_name")
        if implementation_module is None:
            implementation_module = feature_info.get("impl_module")

        cli_flag_found = False
        cli_flag_paths: List[str] = []
        if cli_flag:
            cli_flag_paths = self.trace_cli_flag(cli_flag)
            cli_flag_found = len(cli_flag_paths) > 0

        stage_found = False
        stage_path: Optional[str] = None
        if stage_name:
            stage_path = self.trace_stage(stage_name)
            stage_found = stage_path is not None

        import_chain: List[str] = []
        implementation_found = False
        implementation_path: Optional[str] = None
        if implementation_module:
            import_chain = self.trace_import_chain(implementation_module)
            found_entries = [c for c in import_chain if "NOT FOUND" not in c and "ERROR" not in c]
            implementation_found = len(found_entries) > 0
            for c in found_entries:
                if "-> " in c:
                    p = c.split("-> ", 1)[1]
                    if p and p != "NOT FOUND" and p != "(namespace)" and p != "(built-in)":
                        if os.path.exists(p):
                            implementation_path = p
                            break
                    else:
                        implementation_path = p
                        break

        runtime_paths = self.trace_runtime_path(feature_name)
        test_files = self.find_test_files(feature_name)

        missing_links: List[str] = []
        if cli_flag and not cli_flag_found:
            missing_links.append(f"cli_flag '{cli_flag}' not found in build.py")
        if stage_name and not stage_found:
            missing_links.append(f"stage '{stage_name}' not found in build.py")
        if implementation_module and not implementation_found:
            missing_links.append(f"implementation module '{implementation_module}' not importable")
        if feature_info.get("runtime_file") and not runtime_paths:
            missing_links.append(f"runtime file '{feature_info['runtime_file']}' not found")
        if feature_info.get("test_file") and not test_files:
            missing_links.append(f"test file '{feature_info['test_file']}' not found")

        has_cli = cli_flag is None or cli_flag_found
        has_phase = stage_name is None or stage_found
        has_impl = implementation_module is None or implementation_found
        has_runtime = (feature_info.get("runtime_file") is None) or len(runtime_paths) > 0
        has_tests = (feature_info.get("test_file") is None) or len(test_files) > 0
        all_found = has_cli and has_phase and has_impl and has_runtime and has_tests
        any_missing = not has_cli or not has_phase or not has_impl or not has_runtime or not has_tests

        if not cli_flag and not stage_name and not implementation_module:
            all_found = False

        # `any_missing` is exactly `not all_found`, so the original
        # if/elif/else never reached UNREACHABLE: a feature with EVERY
        # declared link missing was reported PARTIALLY_REACHABLE -- false
        # confidence in dead protections, the exact blind spot this
        # analysis exists to remove.  Count what was actually found among
        # the declared dimensions: nothing found means UNREACHABLE.
        declared_found = 0
        if cli_flag and cli_flag_found:
            declared_found += 1
        if stage_name and stage_found:
            declared_found += 1
        if implementation_module and implementation_found:
            declared_found += 1
        if feature_info.get("runtime_file") and runtime_paths:
            declared_found += 1
        if feature_info.get("test_file") and test_files:
            declared_found += 1

        if all_found:
            status = ReachabilityStatus.REACHABLE
        elif any_missing and declared_found > 0:
            status = ReachabilityStatus.PARTIALLY_REACHABLE
        else:
            status = ReachabilityStatus.UNREACHABLE

        # LA-787: the pre-fix forced UNREACHABLE whenever three or more
        # links were missing -- even when the CORE reachability evidence
        # (CLI flag, stage wiring, implementation module) was all found
        # and only optional runtime/test metadata was absent.  Raw
        # missing-link COUNT is not a consistent lattice: dimensions
        # differ in kind.  The override is removed; the lattice above
        # already classifies by what was found among declared
        # dimensions, and missing optional metadata surfaces in
        # missing_links for honest reporting without corrupting status.

        if not cli_flag and not stage_name and not implementation_module and not feature_info.get("runtime_file"):
            status = ReachabilityStatus.UNREACHABLE

        return FeatureReachability(
            feature_name=feature_name,
            status=status,
            archived=is_archived,
            cli_flag_found=cli_flag_found,
            cli_flag_path=cli_flag_paths,
            stage_found=stage_found,
            stage_path=stage_path,
            import_chain=import_chain,
            implementation_found=implementation_found,
            implementation_path=implementation_path,
            runtime_paths=runtime_paths,
            test_files=test_files,
            missing_links=missing_links,
        )

    def analyze_all_features(self) -> Dict[str, FeatureReachability]:
        """Analyse reachability for every feature in the feature map."""
        results: Dict[str, FeatureReachability] = {}
        for feature_name in ALL_FEATURES:
            results[feature_name] = self.analyze_feature(feature_name)
        return results

    def generate_report(self) -> ReachabilityReport:
        """Run analysis on all features and return a ReachabilityReport with counts."""
        features = self.analyze_all_features()
        # LA-790: archived features are a separate population -- counting
        # them as live unreachable/partial distortions coverage metrics
        # with features the pipeline no longer claims to provide.
        live = [f for f in features.values() if not f.archived]
        archived = sum(1 for f in features.values() if f.archived)
        reachable = sum(1 for f in live if f.status == ReachabilityStatus.REACHABLE)
        partially = sum(1 for f in live if f.status == ReachabilityStatus.PARTIALLY_REACHABLE)
        unreachable = sum(1 for f in live if f.status == ReachabilityStatus.UNREACHABLE)
        timestamp = datetime.now(timezone.utc).isoformat()
        return ReachabilityReport(
            features=features,
            reachable_count=reachable,
            partially_reachable_count=partially,
            unreachable_count=unreachable,
            total_features=len(features),
            archived_count=archived,
            timestamp=timestamp,
        )