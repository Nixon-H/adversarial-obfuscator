import struct

from scripts.transfer.measure import mann_whitney_u
from scripts.distributed.cross_process import CrossProcessBinder
from scripts.distributed.diversity_pool import DistributedDiversityPool
from scripts.distributed.remote_unlock import RemoteUnlockClient, RemoteUnlockServer
from scripts.distributed.multi_host import MultiHostExecutor
from scripts.gpu.gpu_execution import _simulate_kernel_decrypt, _simulate_kernel_encrypt


def test_mann_whitney_exact_center_has_unit_pvalue():
    u, p = mann_whitney_u([1, 2], [1, 2])
    assert u == 2.0
    assert p == 1.0


def test_cross_process_transfer_receive_roundtrip():
    cpb = CrossProcessBinder()
    chain = cpb.bind_across_processes([(b"payload", 1), (b"other", 2)])
    state = cpb.transfer_state(chain, 1, 2, 0)
    assert state is not None
    assert cpb.receive_state(chain, 1, 2, 0, state) == b"payload"
    tampered = state[:-33] + bytes([state[-33] ^ 1]) + state[-32:]
    assert cpb.receive_state(chain, 1, 2, 0, tampered) is None


def test_diversity_fallback_variants_execute_like_base():
    source = "def f():\n    x = 1\n    return x\n"
    dp = DistributedDiversityPool()
    variants = dp.generate_variants(source, 4)
    assert len({v.code for v in variants}) == 4
    for variant in variants:
        ns = {}
        exec(variant.code, ns)
        assert ns["f"]() == 1
    assert dp.verify_semantic_equivalence() is True


def test_remote_unlock_token_is_bound_to_fragment():
    server = RemoteUnlockServer()
    client = RemoteUnlockClient()
    client.bind_server(server)
    token = client.request_unlock(1)
    assert server.verify_token(token) is True
    original = token.fragment_id
    token.fragment_id = 2
    assert server.verify_token(token) is False
    token.fragment_id = original
    assert server.verify_token(token) is True


def test_multi_host_deployment_deserializes_multiple_edges():
    exe = MultiHostExecutor(num_hosts=2, deployment_seed=7)
    exe.assign_functions([("a", "pass"), ("b", "pass"), ("c", "pass")])
    exe.build_call_graph([(0, 1), (1, 2)])
    restored = MultiHostExecutor.deserialize_deployment(exe.serialize_deployment())
    assert [(e.caller_id, e.callee_id) for e in restored._edges] == [(0, 1), (1, 2)]


def test_gpu_encrypt_decrypt_simulation_roundtrip():
    key = [1, 2, 3, 4]
    data = list(range(16))
    assert _simulate_kernel_decrypt(_simulate_kernel_encrypt(data, key), key) == data


def test_userfaultfd_message_format_is_32_bytes():
    assert struct.calcsize("=QQQBBxxxxxx") == 32


def test_multi_binary_erasure_roundtrip_preserves_padding_and_missing_shares():
    from scripts.distributed.multi_binary import MultiBinaryDistributor
    dist = MultiBinaryDistributor(master_secret=b"m" * 32)
    fragments = [b"abcdef", b"xyz"]
    binaries, _ = dist.distribute(fragments, 4, threshold=2)
    assert dist.reconstruct(binaries[:2]) == fragments
