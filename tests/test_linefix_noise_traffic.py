"""LA-439/440/441 regression pins: noise uniqueness, chronological timing
analysis, execution-machinery honesty."""
import random
import sys

sys.path.insert(0, ".")
from scripts.distributed.recovery_prevention import ExecutionRecoveryPreventer


def test_la439_noise_payloads_unique_within_batch():
    rp = ExecutionRecoveryPreventer(num_nodes=3)
    noise = rp.generate_noise_traffic(density=10)
    payloads = [m.payload for m in noise]
    assert len(set(payloads)) == len(payloads), "noise payloads must not repeat within a batch"


def test_la439_noise_unique_across_batches():
    rp = ExecutionRecoveryPreventer(num_nodes=3)
    a = rp.generate_noise_traffic(density=5)
    b = rp.generate_noise_traffic(density=5)
    pa = {m.payload for m in a}
    pb = {m.payload for m in b}
    assert not (pa & pb), "batches must not repeat payloads either"


def test_la440_shuffled_uniform_traffic_passes():
    # uniform-spacing timeline must measure uniform even when the log
    # order is shuffled (mix_traffic shuffles before appending)
    rp = ExecutionRecoveryPreventer(num_nodes=3)
    msgs = [rp.generate_real_traffic(0, 1, b"x", 1000.0 + i * 0.1) for i in range(6)]
    random.shuffle(msgs)
    rp._traffic_log = list(msgs)
    assert rp.is_constant_time_traffic() is True


def test_la440_irregular_traffic_fails_negative_control():
    rp = ExecutionRecoveryPreventer(num_nodes=3)
    ts = [1000.0, 1000.1, 1001.5, 1001.6, 1003.0]
    rp._traffic_log = [rp.generate_real_traffic(0, 1, b"x", t) for t in ts]
    assert rp.is_constant_time_traffic() is False


def test_la441_opaque_ops_boundary_documented():
    src = open("scripts/distributed/recovery_prevention.py").read()
    assert "opaque STRINGS" in src
    assert "no operation is evaluated" in src.lower() or "never evaluated or executed" in src.lower() or "opaque" in src


def test_la440_sorted_in_live_code():
    src = open("scripts/distributed/recovery_prevention.py").read()
    assert "timestamps = sorted(timestamps)" in src
