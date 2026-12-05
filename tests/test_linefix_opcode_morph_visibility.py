"""LA-231 regression pins: opcode morphing's 3.11+ inertness is correct
engineering (inline caches/quickened bytecode) but must never be silent —
operators hear the degradation once per process with the reason."""
import sys, os, warnings
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_inertness_warns_on_modern_python():
    if sys.version_info < (3, 11):
        return  # protection available there — nothing to warn about
    from obfuscator.core.sources import OpcodeMorpher
    OpcodeMorpher._inert_warned = False
    co = compile("x = 1", "<t>", "exec")
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        OpcodeMorpher(42).morph(co)
        assert any("opcode morphing is unavailable" in str(x.message) for x in w)


def test_warning_once_per_process():
    if sys.version_info < (3, 11):
        return
    from obfuscator.core.sources import OpcodeMorpher
    OpcodeMorpher._inert_warned = False
    co = compile("x = 1", "<t>", "exec")
    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        OpcodeMorpher(42).morph(co)
    with warnings.catch_warnings(record=True) as w2:
        warnings.simplefilter("always")
        OpcodeMorpher(42).morph(co)
        assert not any("opcode morphing" in str(x.message) for x in w2)


def test_identity_behavior_consistent():
    if sys.version_info < (3, 11):
        return
    from obfuscator.core.sources import OpcodeMorpher
    co = compile("x = 1", "<t>", "exec")
    out = OpcodeMorpher(42).morph(co)
    assert out.co_code == co.co_code  # identity — runtime demap consistency


def test_reason_documented_in_source():
    src = open(os.path.join(os.path.dirname(__file__), "..", "obfuscator", "core", "sources.py")).read()
    assert "inline cache" in src or "quickened" in src
