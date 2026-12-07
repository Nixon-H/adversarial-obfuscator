"""LA-1607/LA-613/LA-1295: memory-isolation evidence has an honest scope.

Comparing two Python bytearrays is not GPU memory-isolation evidence.  The
software fallback is measured across a real process boundary with a shared-
memory positive control, while the legacy GPU claim fails closed unless
device memory itself is measured.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.gpu.hybrid_protection import HybridProtector


def _software_protector():
    hp = HybridProtector(seed=42)
    hp.gpu_executor.use_gpu = False
    return hp


def test_software_isolation_probe_uses_process_boundary_and_control():
    hp = _software_protector()
    hp.gpu_executor.global_mem[:64] = b"\xA5" * 64
    evidence = hp.verify_memory_isolation()
    assert evidence["measured"] is True, evidence
    assert evidence["isolated"] is True, evidence
    assert evidence["scope"] == "software_fallback_process_memory"
    assert evidence["process_boundary_tested"] is True
    assert evidence["positive_control_shared_memory_visible"] is True
    assert evidence["cross_process_executor_canary_visible"] is False
    assert hp.gpu_executor.global_mem[:64] == b"\xA5" * 64


def test_software_process_evidence_does_not_satisfy_gpu_claim():
    hp = _software_protector()
    evidence = hp.verify_memory_isolation()
    assert evidence["isolated"] is True, evidence
    # The defect direction: this narrower software evidence used to be
    # reported as gpu_memory_isolation=True.  The legacy GPU verdict fails
    # closed instead of laundering it into device evidence.
    assert hp.verify_gpu_memory_isolation() is False
    assert hp.gpu_memory_isolation is False


def test_gpu_device_mode_is_unmeasured_not_inherited_from_python_objects():
    hp = HybridProtector(seed=42)
    hp.gpu_executor.use_gpu = True  # exercise the device branch without hardware
    evidence = hp.verify_memory_isolation()
    assert evidence["scope"] == "gpu_device_memory"
    assert evidence["gpu_device_tested"] is False
    assert evidence["measured"] is False
    assert evidence["isolated"] is False
    assert hp.verify_gpu_memory_isolation() is False


def test_protection_plan_is_fail_closed_until_explicitly_measured():
    hp = _software_protector()
    plan = hp.generate_protection_plan()
    assert plan["gpu_memory_isolation"] is False
    assert plan["memory_isolation"]["measured"] is False
    assert plan["memory_isolation"]["scope"] == "unmeasured"

    evidence = hp.verify_memory_isolation()
    assert evidence["isolated"] is True, evidence
    plan = hp.generate_protection_plan()
    assert plan["memory_isolation"]["scope"] == "software_fallback_process_memory"
    assert plan["memory_isolation"]["isolated"] is True
    # Even after software measurement, the GPU-device summary stays closed.
    assert plan["gpu_memory_isolation"] is False
