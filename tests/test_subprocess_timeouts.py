"""Live build/verification subprocesses must have explicit deadlines."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIVE_FILES = [
    ROOT / "scripts" / "build.py",
    ROOT / "obfuscator" / "core" / "pipeline.py",
    ROOT / "obfuscator" / "remote_exec.py",
]


def _is_subprocess_run(node):
    """Match subprocess.run in both common AST shapes.

    The original matcher only recognised ``module.subprocess.run``.  Real
    call sites use ``import subprocess; subprocess.run(...)``, whose AST is
    Attribute(value=Name('subprocess'), attr='run'), so the scan matched zero
    calls and could not fail.
    """
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
        return False
    if node.func.attr != "run":
        return False
    value = node.func.value
    return (
        (isinstance(value, ast.Name) and value.id == "subprocess")
        or (isinstance(value, ast.Attribute) and value.attr == "subprocess")
    )


def _unbounded_run_calls(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    missing = []
    found = []
    for node in ast.walk(tree):
        if not _is_subprocess_run(node):
            continue
        found.append(node.lineno)
        if not any(kw.arg == "timeout" for kw in node.keywords):
            missing.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    return found, missing


def test_direct_subprocess_run_calls_have_timeouts():
    missing = []
    found = []
    for path in LIVE_FILES:
        file_found, file_missing = _unbounded_run_calls(path)
        found.extend(file_found)
        missing.extend(file_missing)
    assert len(found) >= 15, (
        "the scan found too few live subprocess.run call sites to be meaningful"
    )
    assert not missing, "unbounded subprocess.run calls: " + ", ".join(missing)


def test_scanner_negative_control():
    tree_source = "import subprocess\nsubprocess.run(['x'])\nsubprocess.run(['x'], timeout=1)\n"
    tree = ast.parse(tree_source, filename="probe-negative-control.py")
    calls = [n for n in ast.walk(tree) if _is_subprocess_run(n)]
    assert len(calls) == 2
    assert [any(kw.arg == "timeout" for kw in n.keywords) for n in calls] == [False, True]
