"""LA-136 regression pins: IR-level CFG poisoning is honestly contracted as
non-functional scaffolding — it must never be cited as a working protection."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_honest_contract_present():
    import inspect
    import obfuscator.replay_poison as rp
    doc = inspect.getdoc(rp.inject_cfg_poisoning)
    assert "NOT a working" in doc and "protection" in doc
    assert "no-op" in doc


def test_working_impl_correctly_cited():
    import inspect
    import obfuscator.replay_poison as rp
    doc = inspect.getdoc(rp.inject_cfg_poisoning)
    assert "llvmgen/passes.py" in doc, "must direct to the real implementation"
