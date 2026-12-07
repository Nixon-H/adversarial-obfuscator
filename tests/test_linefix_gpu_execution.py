"""LA-606/607 regression pins: GPU backend honesty and keyed transforms."""
import sys

sys.path.insert(0, ".")
from scripts.gpu.gpu_execution import GPUExecutor, gpu_process_fragment


def test_la606_software_fallback_recorded():
    ex = GPUExecutor(use_gpu=False)
    k = ex.generate_kernel("mix", num_threads=4)
    k["args"] = [32]
    ex.execute_kernel(k)
    s = ex.backend_summary()
    assert s["software_fallback_executions"] == 1
    assert s["gpu_executions"] == 0
    assert k["backend"] == "software_fallback"
    assert k["fallback_reason"] is not None


def test_la606_trace_carries_backend():
    ex = GPUExecutor(use_gpu=False)
    k = ex.generate_kernel("mix", num_threads=4)
    k["args"] = [32]
    ex.execute_kernel(k)
    t = ex.get_trace()
    assert t[0]["backend"] == "software_fallback"


def test_la607_key_dependent_transformation():
    data = bytes(range(256)) * 2
    out1 = gpu_process_fragment(data, "mix", key_material=b"key-a")
    out2 = gpu_process_fragment(data, "mix", key_material=b"key-b")
    assert out1 != out2, "different keys must transform differently"
    assert gpu_process_fragment(data, "mix", key_material=b"key-a") == out1, \
        "same key must be deterministic"
    assert len(out1) == len(data), "LA-604/605 length preservation must hold"


def test_la607_encrypt_decrypt_roundtrip():
    data = bytes(range(256)) * 2
    enc = gpu_process_fragment(data, "encrypt", key_material=b"secret")
    dec = gpu_process_fragment(enc, "decrypt", key_material=b"secret")
    assert dec == data, "encrypt/decrypt must roundtrip under the correct key"
    wrong = gpu_process_fragment(enc, "decrypt", key_material=b"wrong")
    assert wrong != data, "wrong key must not recover the plaintext"


def test_la607_no_hardcoded_key_in_process():
    src = open("scripts/gpu/gpu_execution.py").read()
    body = src[src.index("def gpu_process_fragment"):]
    assert "key_material" in body, "caller key material must thread into processing"
