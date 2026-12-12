"""Regression pins for VM global resolution in native artifacts.

The 2026-12-08 release-candidate defect was runtime-only: the transformed
Python source was internally consistent, but the Cython-compiled blob raised
``NameError: name '_nx_<hex>' is not defined`` when a virtualized function
loaded a renamed module-level constant.  The root mechanism is narrower than
renaming: the emitted VM handlers resolved module variables through an
indirect ``builtins.globals()`` call.  Cython compiles a direct ``globals()``
call to the module namespace, but an indirect builtin call inside a native
function can observe the wrong frame globals (measured: the importlib
bootstrap namespace).  These tests pin the end-to-end artifact contract and
the pure-Python controls that must not regress.
"""

import ast
import contextlib
import io
import os
import re
import subprocess
import sys

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_BUILD_TIMEOUT = 2400

sys.path.insert(0, REPO_ROOT)

from obfuscator.core.sources import apply_ast_mutation  # noqa: E402
from obfuscator.vm_dispatch import virtualize_source  # noqa: E402
from tests._artifact_run import run_artifact  # noqa: E402


_PAYLOAD = '''\
MARKER = "NX-NATIVE-GLOBAL-MARKER"


def report():
    return MARKER


def local_report():
    marker = "NX-NATIVE-LOCAL-MARKER"
    return marker


if __name__ == "__main__":
    print(report())
    print(local_report())
'''

_MIN_OPTS = {
    "cfg_flatten": False,
    "opaque_predicates": False,
    "exception_flow": False,
    "fragment_strings": False,
    "mba_subs": False,
    "obf_calls": False,
    "bogus_exceptions": False,
    "split_vars": False,
    "unfold_constants": False,
    "strip_meta": False,
    "dynamic_code": False,
    "enhanced_junk": False,
    "break_decompiler": False,
    "code_checksums": False,
    "unicode_ids": False,
    "symbol_rename": True,
    "temporal_redundancy": False,
}


def _run_source(code):
    ns = {"__name__": "__main__"}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(code, "<vm-native-global-test>", "exec"), ns)
    return buf.getvalue()


def _mutate(src, family):
    opts = dict(_MIN_OPTS)
    opts["vm_dispatch"] = family
    out, _ = apply_ast_mutation(src, opts, strict=False)  # isolated unit-test composition seam: strict mode is the fail-closed production path
    return out


def _module_bindings(tree):
    binds = set()
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            binds.add(stmt.name)
        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    binds.add(target.id)
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            binds.add(stmt.target.id)
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
            for alias in stmt.names:
                binds.add((alias.asname or alias.name).split(".")[0])
    return binds


@pytest.fixture(scope="module")
def native_only_artifact(tmp_path_factory):
    """Build the repro shape once through the real pipeline CLI.

    ``--package native-only`` removes the bytecode fallback, so successful
    marker output is positive evidence that the Cython blob itself executed;
    a Python fallback cannot camouflage the regression.
    """
    work = tmp_path_factory.mktemp("vm_native_global_resolution")
    source = os.path.join(str(work), "payload.py")
    with open(source, "w", encoding="utf-8") as fh:
        fh.write(_PAYLOAD)
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    build = subprocess.run(
        [sys.executable, "-m", "obfuscator.core.pipeline", "build",
         source, "--in-place", "--package", "native-only"],
        cwd=str(work), env=env, capture_output=True, text=True,
        timeout=_BUILD_TIMEOUT)
    assert build.returncode == 0, (
        "native-only CLI build failed\nstdout tail:\n%s\nstderr tail:\n%s"
        % (build.stdout[-4000:], build.stderr[-4000:]))
    artifact = os.path.join(str(work), "dist", "payload_protected.py")
    assert os.path.exists(artifact), (
        "pipeline CLI produced no artifact; stdout tail:\n%s"
        % (build.stdout[-3000:],))
    return artifact


@pytest.mark.nixon_timeout(2500)
def test_native_only_artifact_resolves_renamed_module_global(native_only_artifact):
    """End-to-end reproduction: a module constant referenced inside a
    virtualized function must resolve in the shipped native module.

    Before the fix the fallback-bearing shipped artifact exited 79 with
    ``NameError: name '_nx_<hex>' is not defined``; the stricter native-only
    build used here failed closed instead of producing the markers.  The
    second marker is a positive control for the ordinary local-constant
    shape sharing the same artifact, so the run proves both paths rather
    than merely the absence of one NameError.
    """
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    proc = run_artifact(
        native_only_artifact, timeout=120, env=env,
        cwd=os.path.dirname(native_only_artifact))
    assert proc.returncode == 0, (
        "native artifact failed\nstdout tail:\n%s\nstderr tail:\n%s"
        % (proc.stdout[-3000:], proc.stderr[-4000:]))
    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    assert "NX-NATIVE-GLOBAL-MARKER" in lines, proc.stdout[-2000:]
    assert "NX-NATIVE-LOCAL-MARKER" in lines, proc.stdout[-2000:]
    assert not re.search(r"NameError: name '_nx_[0-9a-f]+' is not defined",
                         proc.stderr), proc.stderr[-2000:]


def test_transformed_python_positive_controls_execute_for_both_vm_families():
    """Positive control: the pure-Python form of both VM families remains
    exact for the module-global shape and for an unrelated local shape.  A
    fix that disables virtualization or breaks ordinary locals must fail
    here rather than hide behind the native-only end-to-end test."""
    ref = _run_source(_PAYLOAD)
    assert "NX-NATIVE-GLOBAL-MARKER" in ref
    assert "NX-NATIVE-LOCAL-MARKER" in ref
    for family in ("a", "b"):
        out = _mutate(_PAYLOAD, family)
        assert out.count("_code = ((") >= 2, (
            family, "expected report() and local_report() to virtualize")
        assert _run_source(out) == ref, family


def test_vm_global_reference_operands_remain_module_bound_after_renaming():
    """Negative consistency control: no symbolic global operand may dangle
    after the renaming pipeline.  This is the exact invariant the native
    artifact's NameError violated at runtime; pinning it in the emitted
    Python guards against a fix that merely makes one spelling lattice
    consistent while dropping another reference."""
    for family in ("a", "b"):
        out = _mutate(_PAYLOAD, family)
        tree = ast.parse(out)
        bindings = _module_bindings(tree)
        refs = set()
        for node in ast.walk(tree):
            if (isinstance(node, ast.Tuple) and len(node.elts) == 2
                    and isinstance(node.elts[0], ast.Constant)
                    and node.elts[0].value == "g"
                    and isinstance(node.elts[1], ast.Constant)
                    and isinstance(node.elts[1].value, str)):
                refs.add(node.elts[1].value)
        assert refs, (family, "no typed global operands found; virtualization did not engage")
        missing = refs - bindings
        assert not missing, (family, "dangling VM global operands: %r" % sorted(missing))


def test_builtin_shadowing_shape_still_virtualizes_and_executes():
    """No-feature-removal control for the handler namespace: a payload may
    use ``globals`` as an ordinary parameter name while also reading a real
    module global.  The emitted interpreter must keep both namespaces
    distinct instead of dropping virtualization for this previously
    supported shape."""
    src = (
        "MARKER = 'module-value'\n"
        "def choose(globals):\n"
        "    return (globals, MARKER)\n"
        "print(choose('parameter-value'))\n"
    )
    ref = _run_source(src)
    assert "parameter-value" in ref and "module-value" in ref
    for family in ("a", "b"):
        code, stats = virtualize_source(src, seed=7, family=family)
        assert stats["virtualized"] == 1, (family, stats)
        assert _run_source(code) == ref, family


def test_module_globals_capture_collision_dodges_payload_binding():
    """The capture is support state, so it must never overwrite or capture
    a payload binding that happens to use its preferred spelling.  The
    indexed fallback keeps the user's value and the VM's namespace object
    in distinct bindings."""
    src = (
        "_nx_vm_module_globals = 'user-value'\n"
        "MARKER = 'module-value'\n"
        "def report():\n"
        "    return (MARKER, _nx_vm_module_globals)\n"
        "print(report())\n"
    )
    ref = _run_source(src)
    assert "user-value" in ref and "module-value" in ref
    for family in ("a", "b"):
        code, stats = virtualize_source(src, seed=7, family=family)
        assert stats["virtualized"] == 1, (family, stats)
        assert "_nx_vm_module_globals_0 = globals()" in code, family
        assert _run_source(code) == ref, family


def test_relative_import_resolution_uses_the_captured_module_namespace(tmp_path):
    """The VM compiler also uses module globals as the ``__import__``
    anchor for relative imports.  That is compiler-generated support use,
    not payload introspection, so it must use the same native-correct
    capture channel rather than an indirect ``globals()`` builtin call."""
    import importlib

    src = "def f():\n    from .helper import VALUE\n    return VALUE\n"
    for family in ("a", "b"):
        pkg_name = "pkg_vmrel_%s" % family
        pkg = tmp_path / pkg_name
        pkg.mkdir()
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "helper.py").write_text("VALUE = 42\n", encoding="utf-8")
        code, stats = virtualize_source(src, seed=7, family=family)
        assert stats["virtualized"] == 1, (family, stats)
        assert "('g', '_nx_vm_module_globals')" in code, family
        (pkg / "mod.py").write_text(code, encoding="utf-8")
        sys.path.insert(0, str(tmp_path))
        try:
            for name in list(sys.modules):
                if name == pkg_name or name.startswith(pkg_name + "."):
                    del sys.modules[name]
            module = importlib.import_module(pkg_name + ".mod")
            assert module.f() == 42, family
        finally:
            sys.path.remove(str(tmp_path))
            for name in list(sys.modules):
                if name == pkg_name or name.startswith(pkg_name + "."):
                    del sys.modules[name]


def test_vm_handlers_do_not_use_indirect_builtins_globals():
    """Static root-contract pin for both dispatcher families.

    The indirect carrier form ``<builtins carrier>.globals()`` is exactly
    the construct Cython resolves against the wrong frame namespace.  The
    emitted handlers must use a module-namespace channel that remains the
    payload module's own globals after compilation, while the module-level
    capture itself may use the direct builtin spelling (which Cython
    special-cases correctly).
    """
    src = "MARKER = 'x'\ndef report():\n    return MARKER\n"
    for family in ("a", "b"):
        code, stats = virtualize_source(src, seed=7, family=family)
        assert stats["virtualized"] == 1, (family, stats)
        assert ".globals()" not in code, (
            family, "VM handler still resolves module globals through an indirect builtin")
        assert "globals()" in code, (
            family, "no direct module-globals capture found; pass-through or removal is camouflage")
