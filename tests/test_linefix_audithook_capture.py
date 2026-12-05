"""LA-173 regression pins: the original addaudithook is not reachable as a
predictable global, the canary registers through the gate, and the wrapper
still delegates correctly."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _snippet():
    import obfuscator.hook_detector as hd
    return hd.emit_snippet()


def test_original_global_deleted():
    src = _snippet()
    assert "del _nx_orig_addaudithook" in src


def test_capture_by_default():
    src = _snippet()
    assert "_orig=_nx_orig_addaudithook" in src
    assert "_r = _orig(_hook, *args, **kwargs)" in src


def test_canary_through_gate():
    src = _snippet()
    assert "_sys.addaudithook(_nx_audit_canary)" in src
    # no direct-original canary registration anywhere
    assert "_nx_orig_addaudithook(_nx_audit_canary)" not in src


def test_no_post_deletion_reference():
    src = _snippet()
    del_pos = src.find("del _nx_orig_addaudithook")
    assert del_pos != -1
    post = src[del_pos:]
    assert "_nx_orig_addaudithook(" not in post


def test_wrapper_identity_check_intact():
    src = _snippet()
    # the replacement-detection feature (wrapper identity check) survives
    assert "_NX_AUDIT_WRAPPER_ID" in src
    compile(src, "<t>", "exec")
