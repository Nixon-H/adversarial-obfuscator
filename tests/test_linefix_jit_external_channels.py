"""LA-215/216 regression pins: external JIT channels are observational —
the in-process Python execution is always authoritative, subprocess stdout
never substitutes for return values, and plaintext .jit temp files are
deleted even on timeout/exception paths."""
import sys, os, ast, random, stat, glob, hashlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _rewrite_rust(src):
    from obfuscator.core.transforms import DynamicCodeGenerator
    for seed in range(40):
        random.seed(seed)
        gen = DynamicCodeGenerator(use_rust_jit=True)
        out = gen.visit(ast.parse(src))
        ast.fix_missing_locations(out)
        t = ast.unparse(out)
        if "RUNTIME_JIT_BIN" in t:
            return t
    raise AssertionError("rust jit path never emitted")


def _mkbin(tmp_path, script):
    binp = tmp_path / "fakejit"
    binp.write_text(script)
    binp.chmod(binp.stat().st_mode | stat.S_IEXEC)
    pin = hashlib.sha256(binp.read_bytes()).hexdigest()
    return str(binp), pin


def test_subprocess_stdout_never_substitutes(tmp_path, monkeypatch):
    binp, pin = _mkbin(tmp_path, "#!/bin/sh\necho GARBAGE-NOT-A-RETURN\nexit 0\n")
    t = _rewrite_rust("def add(a, b):\n    x = a + b\n    y = x * 2\n    return x\n")
    monkeypatch.setenv("RUNTIME_JIT_BIN", binp)
    monkeypatch.setenv("RUNTIME_JIT_BIN_SHA256", pin)
    ns = {}
    exec(compile(t, "<t>", "exec"), ns)
    assert ns["add"](2, 3) == 5


def test_timeout_path_deletes_plaintext(tmp_path, monkeypatch):
    binp, pin = _mkbin(tmp_path, "#!/bin/sh\nsleep 30\n")
    t = _rewrite_rust("def add(a, b):\n    x = a + b\n    y = x * 2\n    return x\n")
    jittmp = tmp_path / "jittmp"
    jittmp.mkdir()
    monkeypatch.setenv("TMPDIR", str(jittmp))
    monkeypatch.setenv("RUNTIME_JIT_BIN", binp)
    monkeypatch.setenv("RUNTIME_JIT_BIN_SHA256", pin)
    ns = {}
    exec(compile(t, "<t>", "exec"), ns)
    assert ns["add"](2, 3) == 5
    assert not glob.glob(str(jittmp / "*.jit"))


def test_spawn_failure_path_deletes_plaintext(tmp_path, monkeypatch):
    # a binary that cannot execute at all (not a script) — spawn failure
    binp, pin = _mkbin(tmp_path, "\xff\xffnot-an-executable")
    t = _rewrite_rust("def add(a, b):\n    x = a + b\n    y = x * 2\n    return x\n")
    jittmp = tmp_path / "jittmp2"
    jittmp.mkdir()
    monkeypatch.setenv("TMPDIR", str(jittmp))
    monkeypatch.setenv("RUNTIME_JIT_BIN", binp)
    monkeypatch.setenv("RUNTIME_JIT_BIN_SHA256", pin)
    ns = {}
    exec(compile(t, "<t>", "exec"), ns)
    assert ns["add"](2, 3) == 5
    assert not glob.glob(str(jittmp / "*.jit"))
