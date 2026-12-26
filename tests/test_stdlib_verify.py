"""Stdlib function auditing (runtime integrity, additive).

Build-time records {qualified_name: sha256} (source hash + bytecode
hash; runtime enforces the bytecode subset only — fast, no source
reads). A monkeypatched stdlib function changes co_code -> mismatch ->
_nx_kill("stdlib-tamper"). Version-bound: enforced only on tag match,
else report-only. No opt-out (hard rule 2026-12-09): no runtime env var
and no build flag can disable the gate.
"""
import ast
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.stdlib_verify import (
    CRITICAL_FUNCTIONS,
    build_audit_context,
    build_tag,
    emit_audit_snippet,
    fingerprint_of,
    verify_audit,
)
from obfuscator.kill_ladder import REASON_CODES, nx_kill

BUILD_PY = os.path.join(os.path.dirname(__file__), "..", "scripts", "build.py")
_BLANK_BLOBS = {"windows": "", "linux": "", "darwin": ""}
_RAW_KEY = bytes(range(32))


def test_reason_registered():
    assert "stdlib-tamper" in REASON_CODES
    assert nx_kill("stdlib-tamper", dry_run=True) == ["exit:137"]


def test_build_tag_recorded():
    ctx = build_audit_context()
    assert ctx["tag"] == build_tag()
    assert isinstance(ctx["funcs"], dict) and isinstance(ctx["runtime"], dict)
    assert len(ctx["funcs"]) >= 20
    assert len(ctx["runtime"]) >= 5


def test_critical_list_sane():
    names = [p for (p, _h) in CRITICAL_FUNCTIONS]
    assert len(names) >= 20
    for name in ("builtins.eval", "builtins.exec", "builtins.compile",
                 "builtins.__import__", "builtins.open",
                 "importlib.import_module", "marshal.loads", "marshal.dumps",
                 "json.loads", "base64.b64decode", "hashlib.sha256",
                 "hmac.new", "subprocess.Popen", "socket.socket"):
        assert name in names, name
    # Our own audit-hook wrapper target must NOT be audited (self-flag).
    assert "sys.addaudithook" not in names


def test_source_preferred_bytecode_fallback():
    pure = fingerprint_of("json.loads", "func")
    assert pure["kind"] == "source+bytecode"
    assert len(pure["sha256"]) == 64 and len(pure["co_sha256"]) == 64
    cfunc = fingerprint_of("os.urandom", "func")
    assert cfunc["kind"] == "identity"
    assert cfunc["co_sha256"] == ""


def test_same_version_match_passes():
    ctx = build_audit_context()
    assert verify_audit(ctx["runtime"], ctx["tag"]) == "ok"


def test_tampered_func_detected():
    import json
    ctx = build_audit_context()
    real = json.loads
    try:
        json.loads = lambda *a, **k: real(*a, **k)  # noqa: E731
        assert verify_audit(ctx["runtime"], ctx["tag"]) == "mismatch"
    finally:
        json.loads = real
    assert verify_audit(ctx["runtime"], ctx["tag"]) == "ok"


def test_version_mismatch_report_only_never_kills():
    ctx = build_audit_context()
    assert verify_audit(ctx["runtime"], "0.0.0-none") == "version-mismatch"
    bad = dict(ctx["runtime"])
    if bad:
        first = sorted(bad)[0]
        bad[first] = "0" * 64
    assert verify_audit(bad, "0.0.0-none") == "version-mismatch"


def test_unresolvable_skipped_not_failed():
    table = {"no.such.module.func": "0" * 64}
    assert verify_audit(table, build_tag()) == "ok"


def test_snippet_compiles_and_310():
    ctx = build_audit_context()
    src = emit_audit_snippet(ctx["runtime"], ctx["tag"])
    compile(src, "<nx_stdlib_gate>", "exec")
    ast.parse(src, feature_version=(3, 10))
    assert "def _nx_stdlib_gate(" in src
    assert "NIXON_STDLIB_AUDIT_OFF" not in src
    assert "version-mismatch" in src


def test_snippet_same_version_ok():
    ctx = build_audit_context()
    src = emit_audit_snippet(ctx["runtime"], ctx["tag"])
    ns = {}
    exec(compile((src).replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"), "<nx_sa_ok>", "exec"), ns)
    assert ns["_nx_stdlib_gate"]() == "ok"


def test_snippet_tamper_mismatch_and_kill():
    import hashlib
    import json as _json
    from obfuscator.stdlib_verify import _nx_semantic_code_digest
    # The gate compares the semantic digest (co_code + consts + names), not
    # the bare co_code hash -- a bare-hash want never matches anything and
    # the kill fires vacuously, proving nothing about tamper detection.
    good = _nx_semantic_code_digest(_json.loads.__code__, hashlib)
    table = {"json.loads": good}
    from obfuscator.frozen_snapshot import build_tag as _tag
    src = emit_audit_snippet(table, _tag())
    src = src.replace(good, "0" * 64, 1)  # simulate patched stdlib
    # Real kill ladder (single failure path), not a hand-rolled stub.
    from obfuscator.kill_ladder import emit_kill_snippet
    code = (emit_kill_snippet()
            + "\n" + src +
            "\n_r = _nx_stdlib_gate()\n"
            "print('GATE:' + str(_r), flush=True)\n"
            "if _r == 'mismatch':\n"
            "    _nx_kill('stdlib-tamper')\n")
    env = dict(os.environ)
    env.pop("NIXON_STDLIB_AUDIT_OFF", None)
    env.setdefault("NIXON_LOG_REDIRECT", "0")
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True,
                          text=True, timeout=60, env=env)
    assert proc.returncode == 137, (proc.returncode, proc.stdout, proc.stderr)
    assert "GATE:mismatch" in proc.stdout
    assert proc.stderr == ""  # silent kill


def test_fresh_interpreter_resolution_is_not_vacuous():
    """Regression pin for the 3.12 fail-open: in a fresh interpreter the
    importlib package alias is absent from sys.modules (only the frozen
    bootstrap is resident), the fallback resolution silently skipped every
    entry, and the gate returned ok with NOTHING verified -- zeros for a
    want still passed.  The pin: a fresh-interpreter gate with a correct
    digest must say ok, and the same gate with a wrong digest must say
    mismatch -- together they prove entries are genuinely resolved and
    compared rather than skipped.
    """
    import hashlib
    import json as _json
    from obfuscator.stdlib_verify import _nx_semantic_code_digest
    good = _nx_semantic_code_digest(_json.loads.__code__, hashlib)
    from obfuscator.frozen_snapshot import build_tag as _tag
    env = dict(os.environ)
    env.pop("NIXON_STDLIB_AUDIT_OFF", None)
    env.setdefault("NIXON_LOG_REDIRECT", "0")
    verdicts = {}
    for label, want in (("correct", good), ("wrong", "0" * 64)):
        src = emit_audit_snippet({"json.loads": want}, _tag())
        code = src + "\nprint('GATE:' + str(_nx_stdlib_gate()), flush=True)\n"
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True,
                              text=True, timeout=60, env=env)
        verdicts[label] = proc.stdout.strip()
    assert verdicts["correct"] == "GATE:ok", verdicts
    assert verdicts["wrong"] == "GATE:mismatch", verdicts


def test_snippet_version_mismatch_report_only():
    ctx = build_audit_context()
    src = emit_audit_snippet(ctx["runtime"], "0.0.0-none")
    code = src + "\nprint('GATE:' + str(_nx_stdlib_gate()))\n"
    env = dict(os.environ)
    env.pop("NIXON_STDLIB_AUDIT_OFF", None)
    env.setdefault("NIXON_LOG_REDIRECT", "0")
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True,
                          text=True, timeout=60, env=env)
    assert proc.returncode == 0, (proc.returncode, proc.stdout, proc.stderr)
    assert "GATE:version-mismatch" in proc.stdout


def test_retired_env_var_has_no_effect():
    # Regression pin (hard rule 2026-12-09): NIXON_STDLIB_AUDIT_OFF once
    # disabled the gate at runtime. The escape hatch is removed; setting it
    # must not change the verdict.
    ctx = build_audit_context()
    src = emit_audit_snippet(ctx["runtime"], ctx["tag"],
                             identity_table=ctx.get("runtime_identity"))
    code = src + "\nprint('GATE:' + str(_nx_stdlib_gate()))\n"
    env = dict(os.environ)
    env["NIXON_STDLIB_AUDIT_OFF"] = "1"
    env.setdefault("NIXON_LOG_REDIRECT", "0")
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True,
                          text=True, timeout=60, env=env)
    assert proc.returncode == 0, (proc.returncode, proc.stdout, proc.stderr)
    assert "GATE:disabled" not in proc.stdout


def test_loader_default_on_has_gate():
    from obfuscator.core.pipeline import generate_hybrid_loader_script
    src, _, _ = generate_hybrid_loader_script(dict(_BLANK_BLOBS), b"",
                                              _RAW_KEY.hex(),
                                              build_id="sa-on-01")
    compile(src, "<sa_on>", "exec")
    assert "def _nx_stdlib_gate" in src
    assert "_NX_STDLIB_TAG" in src
    assert "_NX_STDLIB_FUNCS" in src
    assert '_nx_kill("stdlib-tamper")' in src
    assert '_NX_STDLIB_GATE = "DISABLED"' not in src


def test_loader_stdlib_verify_off_kwarg_absent():
    # Regression pin (hard rule 2026-12-09): the build-time switch that
    # emitted a disabled gate no longer exists as a parameter at all.
    import inspect
    from obfuscator.core.pipeline import generate_hybrid_loader_script
    assert "stdlib_verify_off" not in inspect.signature(
        generate_hybrid_loader_script).parameters


def test_loader_default_gate_ok_in_process():
    from obfuscator.core.pipeline import generate_hybrid_loader_script
    src, _, _ = generate_hybrid_loader_script(dict(_BLANK_BLOBS), b"",
                                              _RAW_KEY.hex(),
                                              build_id="sa-e2e-01",
                                              identity_gate=False,
                                              self_check=False)
    ns = {"__name__": "sa_e2e_loader"}
    exec(compile((src).replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"), "<sa_e2e>", "exec"), ns)
    assert ns.get("_NX_STDLIB_GATE") == "ok"


def test_build_help_has_no_weakening_flags():
    # Hard rule (2026-12-09): integrity gates are unconditional in every
    # build; the exclusion spellings that once consolidated them must not
    # exist on the CLI surface.
    out = subprocess.run([sys.executable, BUILD_PY, "--help"],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-2000:]
    text = out.stdout + out.stderr
    assert "--exclude" not in text
    assert "--no-stdlib-audit" not in text
    assert "--no-snapshot" not in text
    assert "--no-audit-hook-plant" not in text


def test_gate_names_survive_rename_passes():
    from obfuscator.core.sources import apply_ast_mutation
    probe = ("def _x():\n"
             "    a = _nx_stdlib_gate\n"
             "    b = _NX_STDLIB_GATE\n"
             "    c = _NX_STDLIB_TAG\n"
             "    d = _NX_STDLIB_FUNCS\n"
             "    e = _nx_snapshot_gate\n"
             "    f = _NX_SNAPSHOT_GATE\n"
             "    return (a, b, c, d, e, f)\n")
    out, _ = apply_ast_mutation(
        probe, {"symbol_rename": True, "unicode_ids": True})
    for name in ("_nx_stdlib_gate", "_NX_STDLIB_GATE",
                 "_NX_STDLIB_TAG", "_NX_STDLIB_FUNCS",
                 "_nx_snapshot_gate", "_NX_SNAPSHOT_GATE"):
        assert name in out, name



def test_builtin_entries_carry_discriminators():
    """LA-1427: identity-kind entries must carry the discriminator that
    makes monkeypatch substitution detectable -- an empty enforcement
    surface was the original defect."""
    import obfuscator.stdlib_verify as sv
    fp = sv.fingerprint_of("os.urandom", "func")
    assert fp["kind"] == "identity"
    assert fp["co_sha256"] == ""  # still no bytecode -- honest
    assert len(fp.get("disc", "")) == 64, (
        "identity entries without discriminators are unenforceable")
    ctx = sv.build_audit_context()
    assert ctx["runtime_identity"], (
        "no builtin entries reached the runtime enforcement contract")


def test_builtin_substitution_is_detected_live():
    """The decisive direction: replacing a builtin with a Python callable
    must flip the verdict to mismatch -- before LA-1427 the entry was
    skipped entirely and substitution was invisible."""
    import os
    import obfuscator.stdlib_verify as sv
    ctx = sv.build_audit_context()
    assert sv.verify_audit(ctx["runtime"], ctx["tag"],
                           identity_table=ctx["runtime_identity"]) == "ok"
    real = os.urandom
    try:
        os.urandom = lambda n: b"\x00" * n  # noqa: E731
        verdict = sv.verify_audit(ctx["runtime"], ctx["tag"],
                                  identity_table=ctx["runtime_identity"])
    finally:
        os.urandom = real
    assert verdict == "mismatch", (
        "builtin monkeypatch substitution is still invisible")
    # restoration recovers the clean verdict
    assert sv.verify_audit(ctx["runtime"], ctx["tag"],
                           identity_table=ctx["runtime_identity"]) == "ok"


def test_builtin_substitution_detected_in_emitted_snippet():
    """The artifact-side copy must enforce identically -- the live module
    fixing it while shipped artifacts skip builtins is the classic
    multi-copy drift this audit keeps finding."""
    import os
    import obfuscator.stdlib_verify as sv
    ctx = sv.build_audit_context()
    src = sv.emit_audit_snippet(ctx["runtime"], ctx["tag"],
                                identity_table=ctx["runtime_identity"])
    ns = {}
    exec(compile(src, "<t>", "exec"), ns)
    gate = ns["_nx_stdlib_gate"]
    assert gate() == "ok"
    real = os.urandom
    try:
        os.urandom = lambda n: b"\x00" * n  # noqa: E731
        verdict = gate()
    finally:
        os.urandom = real
    assert verdict == "mismatch"
    assert gate() == "ok"


def test_pipeline_passes_identity_table_to_emission():
    """The wiring pin: the pipeline emission must forward the identity
    table or shipped artifacts silently lose builtin enforcement."""
    import inspect
    import obfuscator.core.pipeline as pl
    body = inspect.getsource(pl)
    assert "identity_table" in body, (
        "pipeline emission does not forward runtime_identity -- shipped "
        "artifacts skip builtin enforcement")


def test_strict_getsource_retries_once_then_succeeds(monkeypatch):
    import inspect
    import obfuscator.stdlib_verify as sv
    real = inspect.getsource
    state = {"failed": False}

    def flaky(obj):
        if not state["failed"]:
            state["failed"] = True
            raise OSError(24, "too many open files")
        return real(obj)

    monkeypatch.setattr(inspect, "getsource", flaky)
    fp = sv.fingerprint_of("json.loads", "func", strict=True)
    assert state["failed"], "injection never fired"
    assert fp["sha256"], "transient source-read fault degraded the entry"


def test_strict_getsource_propagates_persistent_failure(monkeypatch):
    import inspect
    import obfuscator.stdlib_verify as sv

    def always_fail(obj):
        raise OSError(24, "too many open files")

    monkeypatch.setattr(inspect, "getsource", always_fail)
    try:
        sv.fingerprint_of("json.loads", "func", strict=True)
    except OSError:
        pass
    else:
        raise AssertionError(
            "persistent source-read failure must propagate in strict mode")
    # non-strict keeps the documented degrade behavior
    fp = sv.fingerprint_of("json.loads", "func", strict=False)
    assert fp["sha256"] == ""


def test_strict_resolve_fault_propagates(monkeypatch):
    import importlib
    import obfuscator.stdlib_verify as sv
    real = importlib.import_module

    def broken(name, package=None):
        if name == "json":
            raise MemoryError("simulated transient import fault")
        return real(name, package)

    monkeypatch.setattr(importlib, "import_module", broken)
    try:
        sv.fingerprint_of("json.loads", "func", strict=True)
    except MemoryError:
        pass
    else:
        raise AssertionError(
            "import machinery fault must propagate in strict mode")
    fp = sv.fingerprint_of("json.loads", "func", strict=False)
    assert fp["kind"] == "unavailable"


def test_builtin_no_source_is_legitimate_not_transient():
    # TypeError from getsource (C/builtin) is the legitimately empty arm:
    # strict mode must not raise for it.
    import obfuscator.stdlib_verify as sv
    fp = sv.fingerprint_of("os.urandom", "func", strict=True)
    assert fp["kind"] in ("identity", "bytecode", "unavailable")


def test_strict_audit_context_propagates(monkeypatch):
    import importlib
    import obfuscator.stdlib_verify as sv
    real = importlib.import_module

    def broken(name, package=None):
        if name == "json":
            raise MemoryError("simulated transient import fault")
        return real(name, package)

    monkeypatch.setattr(importlib, "import_module", broken)
    try:
        sv.build_audit_context(strict=True)
    except MemoryError:
        pass
    else:
        raise AssertionError(
            "build_audit_context(strict=True) must propagate transient faults")
