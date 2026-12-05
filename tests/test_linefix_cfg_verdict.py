"""LA-196/197 regression pins: Mach-O CodeDirectory flags read at the real
0x0C offset; uninstrumented CFG fails the hardening verdict as inert."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_codedirectory_flags_at_real_offset():
    sys.path.insert(0, os.path.dirname(__file__))
    import obfuscator.native_harden as nh
    from test_native_harden import _codesign
    blob = _codesign(runtime=True, restrict=True)
    hr, lv = nh._codesign_flags(bytes(blob))
    assert hr and lv
    hr2, lv2 = nh._codesign_flags(bytes(_codesign(runtime=False, restrict=False)))
    assert not hr2 and not lv2


def test_uninstrumented_cfg_fails_verdict():
    import obfuscator.native_harden as nh
    report = {
        "valid": True, "cfg": True, "cfg_data": True,
        "cfg_instrumented": False, "cfg_function_table": False,
        "cet_compat": True, "aslr": True, "dep": True,
    }
    result = nh.check(report, "windows", "msvc")
    assert result["ok"] is False
    assert "cfg_not_instrumented" in result["inert"]


def test_instrumented_cfg_without_table_is_partial_not_failure():
    import obfuscator.native_harden as nh
    report = {
        "valid": True, "cfg": True, "cfg_data": True,
        "cfg_instrumented": True, "cfg_function_table": False,
        "cet_compat": True, "aslr": True, "dep": True,
    }
    result = nh.check(report, "windows", "msvc")
    assert result["ok"] is True
    assert "cfg_no_function_table" in result["partial"]
