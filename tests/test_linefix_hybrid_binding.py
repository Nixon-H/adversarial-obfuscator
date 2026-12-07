"""LA-611 regression pins: hybrid control/key binding."""
import sys

sys.path.insert(0, ".")
from scripts.gpu.hybrid_protection import HybridProtector


def _hp():
    hp = HybridProtector.__new__(HybridProtector)
    hp.seed = 42
    hp.cpu_control_flow = ["branch", "loop"]
    hp.gpu_crypto_ops = [{"type": "encrypt"}]
    hp._cpu_trace = []
    hp._gpu_trace = []
    return hp


def test_la611_control_input_affects_cpu_state():
    hp = _hp()
    s1 = hp.execute_cpu_control({"mode": "a"})
    s2 = hp.execute_cpu_control({"mode": "b"})
    assert s1 != s2, "distinct control inputs must yield distinct state"
    assert hp.execute_cpu_control({"mode": "a"}) == s1, "deterministic per input"


def test_la611_derived_key_binds_crypto_execution():
    hp = _hp()
    d = bytes(range(64))
    out_a = hp.hybrid_execute({"mode": "a"}, d)
    out_b = hp.hybrid_execute({"mode": "b"}, d)
    assert out_a != out_b, "control input must change crypto output"
    assert out_a != d, "crypto execution must transform, not pass through"


def test_la611_no_discarded_key_derivation():
    src = open("scripts/gpu/hybrid_protection.py").read()
    body = src[src.index("def hybrid_execute("):src.index("def execute_cpu_path")]
    assert "key_material=crypto_key" in body, "derived key must thread into GPU execution"
    assert "_ = self.encrypt_gpu_code" not in body, "no discarded derivation"
