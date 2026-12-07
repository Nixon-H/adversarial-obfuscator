"""LA-1005/1006/1007/1008/1009 regression pins: SMT/proof-infra honesty."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la1005_provenance_memory_keys():
    src = open(ROOT + "/scripts/validation/ir_to_smt.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "hash(str(" not in code
    assert "ALLOCATION PROVENANCE" in src


def test_la1006_phi_declines_no_invented_guards():
    src = open(ROOT + "/scripts/validation/ir_to_smt.py", encoding="utf-8").read()
    # no guard synthesis in code (comment reference allowed)
    assert 'z3.Bool(f"_phi_guard' not in src
    assert 'z3.BoolVal(f"_phi_guard' not in src
    assert "phi nodes encode predecessor-edge control flow" in src


def test_la1007_error_taxonomy():
    from scripts.validation.smt_validator import ValidationResult
    r = ValidationResult(function_name="t", equivalent=None,
                         error="x", error_kind="infrastructure_bug")
    assert r.error_kind == "infrastructure_bug"
    assert ValidationResult(function_name="t", equivalent=True).error_kind is None
    src = open(ROOT + "/scripts/validation/smt_validator.py", encoding="utf-8").read()
    assert "unsupported_construct" in src
    assert "infrastructure_bug" in src


def test_la1008_func_inputs_reset():
    src = open(ROOT + "/scripts/validation/ir_to_smt.py", encoding="utf-8").read()
    # reset must occur inside _translate_function
    idx = src.index("def _translate_function")
    window = src[idx:idx + 900]
    assert "self._func_inputs = []" in window


def test_la1009_signing_honesty():
    src = open(ROOT + "/scripts/verification_bundle/__init__.py", encoding="utf-8").read()
    assert "LA-1009 documentation correction" in src
    bsrc = open(ROOT + "/scripts/verification_bundle/bundler.py", encoding="utf-8").read()
    assert "UNSIGNED" in bsrc
    assert "sign_artifact_auto" in bsrc
