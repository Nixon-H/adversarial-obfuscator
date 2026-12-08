"""Feature-map reference validation.

The feature map is the ground truth for reachability and retirement
analysis.  Every reference it carries must resolve against the live CLI
grammar, the build call graph, the Python module tree, the runtime source
tree, and the tests directory.  This module implements the validation the
reference-integrity tests were written against -- the test predated the
implementation, so the entire suite failed at collection with a missing
module.
"""

import os
from dataclasses import dataclass
from typing import List, Optional

from scripts.reachability.analyzer import ReachabilityAnalyzer
from scripts.reachability.feature_map import ALL_FEATURES

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@dataclass
class Issue:
    feature: str
    field: str
    value: str
    problem: str

    def __str__(self):
        return f"{self.feature}.{self.field}={self.value!r}: {self.problem}"


def _module_file_exists(dotted: str) -> bool:
    path = os.path.join(ROOT, *dotted.split("."))
    return os.path.exists(path + ".py") or os.path.exists(os.path.join(path, "__init__.py"))


def _ast_names_defined(tree) -> set:
    """Function names actually defined in a parsed module (any depth)."""
    import ast as _ast
    return {
        node.name for node in _ast.walk(tree)
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef))
    }


def _ast_names_called(tree) -> set:
    """Names actually referenced in call positions (Name or Attribute
    targets) -- comments and string literals never appear here."""
    import ast as _ast
    names = set()
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Call):
            func = node.func
            if isinstance(func, _ast.Name):
                names.add(func.id)
            elif isinstance(func, _ast.Attribute):
                names.add(func.attr)
    return names


def _parse_python(path):
    import ast as _ast
    try:
        with open(path, encoding="utf-8") as f:
            return _ast.parse(f.read())
    except (OSError, SyntaxError, ValueError):
        return None


def _stage_defined(stage_name: str) -> bool:
    """LA-794: a stage reference resolves only through real wiring --
    an actual function definition in a scripts/stages module or an
    actual call reference in build.py.  The pre-fix matched the raw
    substrings "def name"/"name(" anywhere in file text, so comments,
    string literals, and dead text all counted as wiring evidence."""
    stages_dir = os.path.join(ROOT, "scripts", "stages")
    if os.path.isdir(stages_dir):
        for fname in sorted(os.listdir(stages_dir)):
            if not fname.endswith(".py"):
                continue
            tree = _parse_python(os.path.join(stages_dir, fname))
            if tree is not None and stage_name in _ast_names_defined(tree):
                return True
    build_py = os.path.join(ROOT, "scripts", "build.py")
    if os.path.exists(build_py):
        tree = _parse_python(build_py)
        if tree is not None:
            if stage_name in _ast_names_defined(tree) or \
                    stage_name in _ast_names_called(tree):
                return True
    return False


def validate_feature_map(analyzer: Optional[ReachabilityAnalyzer] = None) -> List[Issue]:
    """Validate every reference in the feature map.  Returns issues;
    an empty list means every reference resolves."""
    if analyzer is None:
        analyzer = ReachabilityAnalyzer()
    issues: List[Issue] = []
    tests_dir = os.path.join(ROOT, "tests")
    runtime_dir = os.path.join(ROOT, "runtime")

    for name, info in sorted(ALL_FEATURES.items()):
        if info.get("archived"):
            # Archived features must NOT advertise live references --
            # that invariant is pinned directly by the test.
            continue

        cli_flag = info.get("cli_flag")
        if cli_flag:
            try:
                if not analyzer.trace_cli_flag(cli_flag):
                    issues.append(Issue(name, "cli_flag", cli_flag,
                                        "does not resolve against the live CLI grammar"))
            except Exception as exc:
                issues.append(Issue(name, "cli_flag", cli_flag,
                                    f"trace raised {type(exc).__name__}: {exc}"))

        stage_name = info.get("stage_name")
        if stage_name and not _stage_defined(stage_name):
            issues.append(Issue(name, "stage_name", stage_name,
                                "not defined in scripts/stages or invoked in build.py"))

        impl_module = info.get("impl_module")
        if impl_module:
            if not _module_file_exists(impl_module):
                issues.append(Issue(name, "impl_module", impl_module,
                                    "module file does not exist"))
            else:
                # LA-794: existence is not implementation evidence --
                # the module must at least parse as Python.
                mod_path = os.path.join(ROOT, *impl_module.split(".")) + ".py"
                if os.path.exists(mod_path) and \
                        _parse_python(mod_path) is None:
                    issues.append(Issue(name, "impl_module", impl_module,
                                        "file exists but does not parse as "
                                        "Python -- not implementation evidence"))

        runtime_file = info.get("runtime_file")
        if runtime_file:
            # Bare filenames refer to the crate sources in runtime/src/;
            # the map carries no directory prefix for them.
            candidates = [
                os.path.join(runtime_dir, "src", runtime_file),
                os.path.join(runtime_dir, runtime_file),
                os.path.join(ROOT, runtime_file),
            ]
            if not any(os.path.exists(c) for c in candidates):
                issues.append(Issue(name, "runtime_file", runtime_file,
                                    "file does not exist in the runtime tree"))

        test_file = info.get("test_file")
        if test_file:
            test_path = os.path.join(tests_dir, test_file)
            if not os.path.exists(test_path):
                issues.append(Issue(name, "test_file", test_file,
                                    "file does not exist in tests/"))
            else:
                # LA-794: bare file existence is not evidence the file
                # exercises the mapped feature.  The test must reference
                # the feature by name, its implementation module, or its
                # stage -- otherwise the link is nominal only.
                try:
                    with open(test_path, encoding="utf-8") as f:
                        test_text = f.read()
                except OSError:
                    test_text = ""
                refs = {name, name.replace("_", "-")}
                impl = info.get("impl_module") or ""
                if impl:
                    refs.add(impl.split(".")[-1])
                    refs.add(impl)
                stage = info.get("stage_name") or ""
                if stage:
                    refs.add(stage)
                if not any(r and r in test_text for r in refs):
                    issues.append(Issue(
                        name, "test_file", test_file,
                        "exists but never references the feature, its "
                        "implementation module, or its stage -- nominal "
                        "link only"))

    return issues


def format_issues(issues: List[Issue]) -> str:
    if not issues:
        return ""
    lines = [f"feature map has {len(issues)} dangling reference(s):"]
    lines.extend(f"  {issue}" for issue in issues)
    return "\n".join(lines)
