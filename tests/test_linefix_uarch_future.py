"""LA-446/458 regression pins."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ---- LA-446 ----

def test_future_imports_hoisted_correctly():
    from scripts.diversity.generator import _hoist_future_imports
    code = "x = 1\nfrom __future__ import annotations\ny = 2\n"
    out = _hoist_future_imports(code)
    assert out.splitlines()[0] == "from __future__ import annotations"
    compile(out, "<t>", "exec")


def test_string_contents_never_hoisted():
    from scripts.diversity.generator import _hoist_future_imports
    # a line inside a triple-quoted string at column zero must survive
    code = ('x = """\nfrom __future__ import annotations\n"""\n'
            'y = 2\n')
    out = _hoist_future_imports(code)
    assert '"""' in out
    assert out.count("from __future__ import") == 1
    # the string content is intact and the module still compiles
    compile(out, "<t>", "exec")
    ns = {}
    exec(compile(out, "<t>", "exec"), ns)
    assert "from __future__ import" in ns["x"]


def test_already_correct_input_unchanged():
    from scripts.diversity.generator import _hoist_future_imports
    code = "from __future__ import annotations\nx = 1\n"
    assert _hoist_future_imports(code) == code


def test_unparseable_input_untouched():
    from scripts.diversity.generator import _hoist_future_imports
    bad = "def broken(:\nfrom __future__ import annotations\n"
    assert _hoist_future_imports(bad) == bad


# ---- LA-458 ----

def test_cache_line_measured_or_zero():
    from scripts.diversity.uarch_diversity import detect_microarchitecture
    info = detect_microarchitecture()
    cl = info["cache_line"]
    assert isinstance(cl, int)
    if "SC_LEVEL1_DCACHE_LINESIZE" in os.sysconf_names:
        assert cl == os.sysconf("SC_LEVEL1_DCACHE_LINESIZE")
    else:
        assert cl == 0  # honest unknown, never fabricated


def test_vendor_normalization_logic():
    # the normalization maps raw processor strings to tokens or unknown
    # -- never leaves a raw marketing string in the vendor slot
    from scripts.diversity.uarch_diversity import detect_microarchitecture
    info = detect_microarchitecture()
    assert info["vendor"] in ("intel", "amd", "unknown")
