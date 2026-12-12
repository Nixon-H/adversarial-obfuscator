"""Wiring tests for Phase-4 tested-but-unwired modules.

Covers: build.py --help shows new flags; generate_hybrid_loader_script
defaults unchanged (no hostguard text when False); hostguard True includes
bind_host; loader always includes secure-temp + vm snippet markers; macros
apply no-op on clean source; hwid_lock kwargs accepted.
"""
import ast
import inspect
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.pipeline import generate_hybrid_loader_script, prepare_obfuscated_source
from obfuscator.macros import apply_macros

BUILD_PY = os.path.join(os.path.dirname(__file__), "..", "scripts", "build.py")

_BLANKS = {"windows": "", "linux": "", "darwin": ""}
_KEY = "00" * 32


def test_build_help_shows_new_flags():
    r = subprocess.run(
        [sys.executable, BUILD_PY, "--help"],
        capture_output=True, text=True, timeout=60,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    out = r.stdout + r.stderr
    # --transforms was deleted from the native pipeline 2026-12-08: its
    # protection passes are unconditional and struct moved to --research.
    # The weakening spellings (`--exclude`, `--anti-rea-level`) are gone
    # with the 2026-12 excision: protection is fixed at maximum, so they
    # must NOT appear in the help surface.
    for flag in ("--access", "--package", "--verify", "--research"):
        assert flag in out, flag
    for dead in ("--exclude", "--anti-rea-level", "--opt-level", "--lowering"):
        assert dead not in out, dead


def test_build_help_defaults():
    r = subprocess.run(
        [sys.executable, BUILD_PY, "--help"],
        capture_output=True, text=True, timeout=60,
    )
    assert r.returncode == 0
    out = r.stdout + r.stderr
    # Hard rule (2026-12-09): the ladder is fixed at maximum; the spelling
    # must not exist on the CLI surface.
    assert "--opt-level" not in out
    assert "--lowering" not in out
    assert "--fast" not in out


def test_loader_signature_defaults():
    sig = inspect.signature(generate_hybrid_loader_script)
    params = sig.parameters
    assert params["hwid"].default == ""
    assert params["trial_seconds"].default is None
    assert params["vm_threshold"].default == 50.0
    assert params["kod"].default is False
    assert params["hostguard"].default is False
    assert params["hwid_lock"].default is False


def test_loader_default_has_no_hostguard():
    src, _, _ = generate_hybrid_loader_script(_BLANKS, b"", _KEY)
    compile(src, "<t>", "exec")
    assert "bind_host" not in src
    assert "check_host" not in src
    assert "isolated_exec" not in src


def test_loader_hostguard_true_includes_bind_host():
    src, _, _ = generate_hybrid_loader_script(_BLANKS, b"", _KEY, hostguard=True)
    compile(src, "<t>", "exec")
    assert "def bind_host" in src
    assert "def check_host" in src
    assert "def isolated_exec" in src


def test_loader_always_includes_secure_temp_and_vm():
    src, _, _ = generate_hybrid_loader_script(_BLANKS, b"", _KEY)
    compile(src, "<t>", "exec")
    # secure-temp markers
    assert "_nx_secure_write" in src
    assert "_nx_purge_stale" in src
    assert "_nx_TRACKED" in src
    # vm snippet markers
    assert "vm_check" in src
    assert "_NX_VM_THRESHOLD" in src
    assert "NIXON_KOD" in src


def test_loader_vm_threshold_embedded():
    src, _, _ = generate_hybrid_loader_script(_BLANKS, b"", _KEY, vm_threshold=75.0)
    compile(src, "<t>", "exec")
    assert "_NX_VM_THRESHOLD = 75.0" in src


def test_loader_kod_and_trial_markers():
    src, _, _ = generate_hybrid_loader_script(
        _BLANKS, b"", _KEY, kod=True, trial_seconds=604800)
    compile(src, "<t>", "exec")
    assert "_NX_KOD_ARMED = True" in src
    assert "_NX_TRIAL_SECONDS = 604800" in src
    src2, _, _ = generate_hybrid_loader_script(_BLANKS, b"", _KEY)
    assert "_NX_KOD_ARMED = False" in src2
    assert "_NX_TRIAL_SECONDS = None" in src2


def test_loader_hwid_lock_flag():
    src, _, _ = generate_hybrid_loader_script(_BLANKS, b"", _KEY)
    assert "_NX_HWID_LOCK = 'DISABLED'" in src
    src2, _, _ = generate_hybrid_loader_script(_BLANKS, b"", _KEY, hwid_lock=True)
    assert "_NX_HWID_LOCK = 'ENABLED'" in src2
    assert "def _nx_hwid_unlock" in src2


def test_macros_noop_on_clean_source():
    src = "def f(a):\n    b = a + 1\n    return b\n"
    out = apply_macros(src)
    assert ast.dump(ast.parse(out)) == ast.dump(ast.parse(src))


def test_macros_apply_hwid():
    out = apply_macros("h = GET_HWID()\n", hwid="HW-1")
    assert "GET_HWID" not in out
    ns = {}
    exec(compile((out).replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"), "<t>", "exec"), ns)
    assert ns["h"] == "HW-1"


def test_prepare_obfuscated_source_applies_macros(tmp_path):
    # Macro expansion is a semantic contract: the markers must be gone and
    # the hwid must reach the expanded code intact.  A literal-presence pin
    # is impossible post-excision because the unconditional string layer
    # fragments and seals every constant -- correctly.  Verify behaviorally:
    # the expanded payload prints the hwid when executed.
    target = tmp_path / "payload.py"
    target.write_text("if IS_OBFUSCATED:\n    print(GET_HWID())\n", encoding="utf-8")
    out = prepare_obfuscated_source(str(target), {"hwid": "HW-9"})
    assert "IS_OBFUSCATED" not in out
    assert "GET_HWID" not in out
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(out, "<prepared>", "exec"), {"__name__": "__main__"})
    assert buf.getvalue() == "HW-9\n"


def test_prepare_obfuscated_source_no_macros_unchanged_semantics(tmp_path):
    # The weakening composition dict this test used to pass is gone with the
    # excision: protection is unconditional, so the output is NEVER the
    # untransformed input.  The contract that survives -- and the one that
    # actually matters -- is behavioural: a macro-free payload still EXECUTES
    # with identical semantics after the maximal transform.
    src = "def f(a):\n    return a + 1\nprint(f(41))\n"
    target = tmp_path / "plain.py"
    target.write_text(src, encoding="utf-8")
    out = prepare_obfuscated_source(str(target), {"hwid": ""})
    assert ast.dump(ast.parse(out)) != ast.dump(ast.parse(src)), (
        "the maximal transform must never emit the untransformed payload")
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(out, "<prepared>", "exec"), {"__name__": "__main__"})
    assert buf.getvalue() == "42\n"
