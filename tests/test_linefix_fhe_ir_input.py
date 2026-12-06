"""LA-263 regression pins: FHE-VM must never compile the unobfuscated
payload as a substitute for missing pipeline IR."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_no_payload_fallback():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage_fhe_vm.py")).read()
    # the actual fallback code shapes must be gone (the names may
    # legitimately survive inside the explanatory comment)
    assert "compile_py_to_ir(source)" not in src
    assert "getattr(args, 'payload'" not in src
    assert 'getattr(args, "payload"' not in src


def test_missing_ir_refuses_honestly():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage_fhe_vm.py")).read()
    assert "refusing to compile the" in src


def test_stage_returns_none_without_ir():
    # behavioral: calling the stage with no IR module must produce no
    # evidence rather than wrong-input evidence.
    import types
    from scripts.stages.stage_fhe_vm import stage_fhe_vm
    args = types.SimpleNamespace(payload=None, fhe_vm=True, fhe_vm_functions=None)
    assert stage_fhe_vm(args, None) is None
