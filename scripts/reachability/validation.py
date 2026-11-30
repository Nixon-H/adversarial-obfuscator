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


def _phase_defined(phase_name: str) -> bool:
    """A phase reference resolves if the function is defined in a
    scripts/phases module or invoked in build.py."""
    phases_dir = os.path.join(ROOT, "scripts", "phases")
    if os.path.isdir(phases_dir):
        for fname in os.listdir(phases_dir):
            if not fname.endswith(".py"):
                continue
            with open(os.path.join(phases_dir, fname)) as f:
                if f"def {phase_name}" in f.read():
                    return True
    build_py = os.path.join(ROOT, "scripts", "build.py")
    if os.path.exists(build_py):
        with open(build_py) as f:
            content = f.read()
        if f"def {phase_name}" in content or f"{phase_name}(" in content:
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

        phase_name = info.get("phase_name")
        if phase_name and not _phase_defined(phase_name):
            issues.append(Issue(name, "phase_name", phase_name,
                                "not defined in scripts/phases or invoked in build.py"))

        impl_module = info.get("impl_module")
        if impl_module and not _module_file_exists(impl_module):
            issues.append(Issue(name, "impl_module", impl_module,
                                "module file does not exist"))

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
            if not os.path.exists(os.path.join(tests_dir, test_file)):
                issues.append(Issue(name, "test_file", test_file,
                                    "file does not exist in tests/"))

    return issues


def format_issues(issues: List[Issue]) -> str:
    if not issues:
        return ""
    lines = [f"feature map has {len(issues)} dangling reference(s):"]
    lines.extend(f"  {issue}" for issue in issues)
    return "\n".join(lines)
