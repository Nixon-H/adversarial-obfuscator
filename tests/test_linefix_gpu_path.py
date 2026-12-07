"""LA-612/613 regression pins: GPU path semantics and memory-isolation honesty."""
import hashlib
import sys

sys.path.insert(0, ".")
from scripts.gpu.gpu_execution import gpu_process_fragment
from scripts.gpu.hybrid_protection import HybridProtector


def _hp():
    hp = HybridProtector.__new__(HybridProtector)
    hp.seed = 42
    hp.cpu_control_flow = ["branch"]
    hp.gpu_crypto_ops = []
    hp._cpu_trace = []
    hp._gpu_trace = []
    return hp


def test_la612_gpu_path_byte_exact_and_transforms():
    hp = _hp()
    d = bytes(range(256))
    out = hp.execute_gpu_path(d)
    assert len(out) == len(d), "output must account for every input byte"
    assert out != d, "must actually transform"
    assert hp.execute_gpu_path(d) == out, "deterministic per seed"


def test_la612_gpu_path_invertible_under_key():
    hp = _hp()
    d = bytes(range(256))
    out = hp.execute_gpu_path(d)
    km = hashlib.sha256(b"hybrid-gpu-path:" + (42).to_bytes(8, "little")).digest()
    assert gpu_process_fragment(out, "decrypt", key_material=km) == d


def test_la612_no_lossy_byte_reduction():
    src = open("scripts/gpu/hybrid_protection.py").read()
    body = src[src.index("def execute_gpu_path"):src.index("def verify_memory_isolation")]
    # scan only live statement lines: the LA-612 docstring mentions the
    # pre-fix form in prose, so check the actual return/expression lines
    live = [
        l.strip() for l in body.splitlines()
        if l.strip().startswith(("return", "ints", "result", "out"))
    ]
    assert not any("b & 0xFF" in l for l in live), \
        "no 64-to-8-bit lossy reduction in executable statements"
    assert "key_material" in body


def test_la613_memory_isolation_honestly_scoped():
    src = open("scripts/gpu/hybrid_protection.py").read()
    body = src[src.index("def verify_memory_isolation"):]
    assert "process-local" in body or "software memory" in body
    assert "not, and is never reported as, GPU" in body or "device" in body
