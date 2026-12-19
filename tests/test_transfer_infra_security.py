import ast
import hashlib
import os
import struct
import sys
import time

import pytest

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
    restored = MultiHostExecutor.deserialize_deployment(exe.serialize_deployment(), deployment_seed=7)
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


# ── extended._spawn_timed: timeout must fire, pipes must not deadlock ──

def test_spawn_timed_hanging_child_times_out():
    from scripts.transfer.extended import _spawn_timed
    t0 = time.perf_counter()
    rc, dt, peak, out, err = _spawn_timed(
        [sys.executable, "-c", "import time; time.sleep(300)"], 2)
    wall = time.perf_counter() - t0
    assert err == b"timeout"
    assert rc is None and dt is None
    # Must return near the deadline, never hang in wait4 forever.
    assert wall < 15


def test_spawn_timed_pipe_filling_child_does_not_deadlock():
    from scripts.transfer.extended import _spawn_timed
    # 8 MiB of stdout far exceeds any pipe buffer: a pipe-based reader
    # that waits for process exit before draining deadlocks here.
    count = 8 * 1024 * 1024
    rc, dt, peak, out, err = _spawn_timed(
        [sys.executable, "-c",
         "import sys; sys.stdout.write('x' * %d)" % count], 20)
    assert rc == 0
    assert len(out) == count


def test_spawn_timed_pipe_fill_then_hang_times_out():
    from scripts.transfer.extended import _spawn_timed
    t0 = time.perf_counter()
    rc, dt, peak, out, err = _spawn_timed(
        [sys.executable, "-c",
         "import sys, time; sys.stdout.write('x' * 4194304);"
         " sys.stdout.flush(); time.sleep(300)"], 2)
    wall = time.perf_counter() - t0
    assert err == b"timeout"
    assert wall < 15


# ── fragment_migration: platform-aware multiprocess migration ──

def test_migrate_multiprocess_from_nonzero_platform_succeeds():
    # Regression: the obsolete _dst_migrate hardcoded the source
    # platform to 0 (X86) in key/MAC derivation, so migrations whose
    # source was ARM or WASM always failed verification.
    from scripts.distributed.fragment_migration import (
        FragmentMigrator, Platform)
    fm = FragmentMigrator(mode="multiprocess")
    variants = {
        Platform.ARM: b"\x00\x00\x00\x00",
        Platform.X86: b"\x90\x90\xc3",
        Platform.WASM: b"\x61\x73\x6d\x01",
    }
    fragment = fm.create_fragment(0, variants)  # current = ARM
    assert fragment.current_platform == Platform.ARM
    migrated = fm.atomic_migrate(fragment, Platform.X86)
    assert migrated is not None
    assert migrated.current_platform == Platform.X86
    assert migrated.migration_count == 1
    # Chain a second hop so neither direction is the accidental X86 case.
    migrated2 = fm.atomic_migrate(migrated, Platform.WASM)
    assert migrated2.current_platform == Platform.WASM
    assert migrated2.migration_count == 2


def test_migrate_multiprocess_missing_target_variant_rolls_back():
    from scripts.distributed.fragment_migration import (
        FragmentMigrator, Platform)
    fm = FragmentMigrator(mode="multiprocess")
    fragment = fm.create_fragment(0, {Platform.X86: b"\x90"})
    result = fm.atomic_migrate(fragment, Platform.ARM)
    # LA-418 honest contract: failure is None, never a truthy rollback
    # copy callers could mistake for success.  Rollback semantics means
    # the ORIGINAL fragment object is never mutated by the failed attempt.
    assert result is None
    assert fragment.current_platform == Platform.X86
    assert fragment.migration_count == 0


def test_migrate_multiprocess_corrupted_target_checksum_rolls_back():
    from scripts.distributed.fragment_migration import (
        FragmentMigrator, Platform)
    fm = FragmentMigrator(mode="multiprocess")
    fragment = fm.create_fragment(
        0, {Platform.X86: b"\x90", Platform.ARM: b"\x00\x00"})
    for v in fragment.variants:
        if v.platform == Platform.ARM:
            v.checksum = b"\x00" * 32  # no longer matches the code
    result = fm.atomic_migrate(fragment, Platform.ARM)
    # LA-418 honest contract: failure is None, never a truthy rollback
    # copy callers could mistake for success.  Rollback semantics means
    # the ORIGINAL fragment object is never mutated by the failed attempt.
    assert result is None
    assert fragment.current_platform == Platform.X86
    assert fragment.migration_count == 0


# ── dist_attestation: worker lifetime must span idle gaps ──

def test_attest_node_worker_survives_idle_gap_beyond_timeout():
    # Regression: the worker used to exit after challenge_timeout + 1
    # idle seconds, so any node whose first/next challenge arrived
    # later failed every subsequent valid attestation.
    import multiprocessing
    from scripts.distributed.dist_attestation import (
        AttestationChallenge, _attest_node)
    ctx = multiprocessing.get_context("spawn")
    in_q, out_q = ctx.Queue(), ctx.Queue()
    challenge_timeout = 0.2
    # Production key material (LA-423): the worker derives pair secrets
    # locally from its own private key and the challenger's public key --
    # it is never handed pair secrets.  The test must do the same.
    from scripts.distributed.dist_attestation import (
        _derive_pair_secret_distributed, _x25519_public)
    worker_secret = os.urandom(32)
    challenger_secret = os.urandom(32)
    challenger_pub = _x25519_public(challenger_secret)
    pubkeys = {0: challenger_pub, 1: _x25519_public(worker_secret)}
    proc = ctx.Process(
        target=_attest_node,
        args=(1, worker_secret, pubkeys, in_q, out_q, challenge_timeout, 3))
    proc.start()
    try:
        # Stay idle well beyond the old challenge_timeout + 1 suicide
        # window, then deliver a valid challenge.
        time.sleep(challenge_timeout + 1.4)
        pair_secret = _derive_pair_secret_distributed(
            challenger_secret, 0, _x25519_public(worker_secret), 1)
        data = struct.pack(">II", 0, 1) + b"\x00" * 16
        import hmac as _hmac
        sig = _hmac.new(pair_secret, data, hashlib.sha256).digest()
        challenge = AttestationChallenge(
            challenger_id=0, challenge_data=data + sig,
            timestamp=time.time(), deadline=time.time() + 30)
        in_q.put((challenge, 1, 0))
        response = out_q.get(timeout=10)
        assert response.success is True
    finally:
        try:
            in_q.put(None)
        except Exception:
            pass
        proc.join(timeout=5)
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=2)


def test_attestation_multiprocess_small_timeout_all_pairs_pass():
    from scripts.distributed.dist_attestation import DistributedAttestation
    da = DistributedAttestation(
        num_nodes=4, challenge_timeout=1.0, mode="multiprocess")
    results = da.run_pairwise_attestation()
    assert len(results) == 6
    assert all(results.values()), results
    assert not da.is_self_destructed()


# ── vm_cluster: control flow exactness + fail-closed partitioning ──

def _call_ret_program():
    return [
        {"op": "loadi", "rd": "r0", "val": 1},   # 0
        {"op": "call", "addr": 3},               # 1: push ret=2, jump to 3
        {"op": "loadi", "rd": "r1", "val": 5},   # 2: return point
        {"op": "loadi", "rd": "r2", "val": 7},   # 3: function body
        {"op": "ret"},                           # 4
    ]


def test_vm_call_lands_on_exact_target_not_plus_one():
    from scripts.distributed.vm_cluster import DistributedVMExecutor
    vm = DistributedVMExecutor()
    vm.load_program(_call_ret_program())
    vm.step()  # pc 0 -> 1
    assert vm.state.program_counter == 1
    vm.step()  # call at 1: must land exactly on 3, not 4
    assert vm.state.program_counter == 3
    vm.step()  # function body at 3 -> fall through to 4
    assert vm.state.program_counter == 4
    vm.step()  # ret: must resume exactly at return address 2
    assert vm.state.program_counter == 2


def test_vm_call_ret_final_state_is_correct():
    from scripts.distributed.vm_cluster import DistributedVMExecutor
    vm = DistributedVMExecutor()
    vm.load_program(_call_ret_program())
    vm.run()
    assert vm.state.registers["r0"] == 1
    assert vm.state.registers["r2"] == 7
    assert vm.state.registers["r1"] == 5


def test_vm_multiprocess_follows_control_flow_like_sequential():
    from scripts.distributed.vm_cluster import DistributedVMExecutor
    seq = DistributedVMExecutor()
    seq.load_program(_call_ret_program())
    seq.run()
    par = DistributedVMExecutor(mode="multiprocess")
    par.load_program(_call_ret_program())
    state = par.run()
    assert state.registers["r1"] == 5
    assert state.registers["r2"] == 7
    assert state.registers["r0"] == seq.state.registers["r0"]


def test_vm_run_multiprocess_partitioned_fails_closed():
    from scripts.distributed.vm_cluster import DistributedVMExecutor
    vm = DistributedVMExecutor(mode="multiprocess")
    vm.load_program([{"op": "loadi", "rd": "r0", "val": 1}])
    with pytest.raises(NotImplementedError):
        vm.run_multiprocess_partitioned()


# ── rop_compiler: fail loudly instead of silently-wrong chains ──

def _rop_compiler():
    from scripts.rop import GadgetFinder, RopCompiler
    finder = GadgetFinder()
    finder.find_gadgets()
    return RopCompiler(finder=finder)


def test_rop_multiplication_compiles_to_real_gadget_not_zero():
    compiler = _rop_compiler()
    tree = ast.parse("def f():\n    x = 6 * 7\n    return x")
    chain = compiler.compile(tree.body[0])
    from scripts.rop.rop_compiler import TRAP_PLACEHOLDER
    assert compiler._var_map["x"] == 42
    assert compiler.warnings == []
    assert TRAP_PLACEHOLDER not in chain.entries


def test_rop_division_fails_loud_not_compiled_as_addition():
    compiler = _rop_compiler()
    tree = ast.parse("def f():\n    x = 100 / 5\n    return x")
    chain = compiler.compile(tree.body[0])
    from scripts.rop.rop_compiler import TRAP_PLACEHOLDER
    assert any("unsupported-binop:Div" in w for w in compiler.warnings)
    assert TRAP_PLACEHOLDER in chain.entries


def test_rop_augassign_unsupported_op_fails_loud():
    compiler = _rop_compiler()
    tree = ast.parse("def f():\n    x = 10\n    x %= 3\n    return x")
    chain = compiler.compile(tree.body[0])
    from scripts.rop.rop_compiler import TRAP_PLACEHOLDER
    assert any("unsupported-augassign:Mod" in w for w in compiler.warnings)
    assert TRAP_PLACEHOLDER in chain.entries


def test_rop_control_flow_constructs_fail_loud():
    from scripts.rop.rop_compiler import TRAP_PLACEHOLDER
    cases = [
        ("def f(x):\n    if x:\n        x = 1\n    return x", "If"),
        ("def f(x):\n    for i in range(3):\n        x = i\n    return x", "For"),
        ("def f(x):\n    while x:\n        x = 0\n    return x", "While"),
    ]
    for src, node_name in cases:
        compiler = _rop_compiler()
        chain = compiler.compile(ast.parse(src).body[0])
        assert any(
            "uncompilable-control-flow:%s" % node_name in w
            for w in compiler.warnings), (node_name, compiler.warnings)
        assert TRAP_PLACEHOLDER in chain.entries


def test_rop_control_flow_strict_mode_raises():
    compiler = _rop_compiler()
    compiler.strict = True
    tree = ast.parse("def f(x):\n    if x:\n        x = 1\n    return x")
    with pytest.raises(NotImplementedError):
        compiler.compile(tree.body[0])


def test_rop_invert_fails_loud_not_passthrough():
    compiler = _rop_compiler()
    tree = ast.parse("def f():\n    x = ~5\n    return x")
    compiler.compile(tree.body[0])
    assert any("unsupported-unaryop:Invert" in w for w in compiler.warnings)


def test_disperse_passes_through_already_spaced_chain_unchanged():
    from scripts.rop import GadgetFinder, PayloadDisperser, RopChain
    finder = GadgetFinder()
    finder.find_gadgets()
    entries = [0x401000, 5, 0x401020, 7, 0x4010F0]
    chain = RopChain(list(entries), source_func="spaced")
    out = PayloadDisperser(finder).disperse(chain, gap_min=16)
    assert out.entries == entries  # values AND order preserved


def test_disperse_refuses_to_corrupt_close_entries():
    from scripts.rop import GadgetFinder, PayloadDisperser, RopChain
    finder = GadgetFinder()
    finder.find_gadgets()
    # Consecutive entries 2 bytes apart cannot be honestly re-spaced:
    # any output satisfying the gap constraint is fabricated.
    chain = RopChain([0x401000, 0x401002, 0x401004], source_func="close")
    with pytest.raises(NotImplementedError):
        PayloadDisperser(finder).disperse(chain, gap_min=16)


# ── hybrid_protection: honest isolation check, no queue deadlock ──

def test_software_memory_isolation_measured_across_process_boundary():
    from scripts.gpu.hybrid_protection import HybridProtector
    hp = HybridProtector()
    hp.gpu_executor.use_gpu = False
    before = bytes(hp.gpu_executor.global_mem[:64])
    assert before == b"\x00" * 64  # fresh executor: previously false-failed
    evidence = hp.verify_memory_isolation()
    assert evidence["measured"] is True, evidence
    assert evidence["isolated"] is True, evidence
    assert evidence["scope"] == "software_fallback_process_memory"
    assert evidence["process_boundary_tested"] is True
    assert evidence["positive_control_shared_memory_visible"] is True
    assert evidence["cross_process_executor_canary_visible"] is False
    assert bytes(hp.gpu_executor.global_mem[:64]) == before


def test_software_memory_isolation_preserves_existing_data():
    from scripts.gpu.hybrid_protection import HybridProtector
    hp = HybridProtector()
    hp.gpu_executor.use_gpu = False
    hp.gpu_executor.global_mem[:64] = b"\xAB" * 64
    evidence = hp.verify_memory_isolation()
    assert evidence["measured"] is True, evidence
    assert evidence["isolated"] is True, evidence
    assert evidence["restored"] is True
    assert bytes(hp.gpu_executor.global_mem[:64]) == b"\xAB" * 64


def test_hybrid_execute_multiprocess_large_output_no_deadlock():
    from scripts.gpu.hybrid_protection import HybridProtector
    hp = HybridProtector()
    hp.cpu_control_flow = ["branch_a", "loop_b"]
    # GPU results are memory-sized (64 KiB) plus pickle framing — right
    # at the pipe-buffer boundary where join-before-drain deadlocks.
    payload = bytes(range(256)) * 1024  # 256 KiB input
    t0 = time.perf_counter()
    cpu_result, gpu_result = hp.hybrid_execute_multiprocess({"test": 1}, payload)
    wall = time.perf_counter() - t0
    assert isinstance(cpu_result, int)
    assert len(gpu_result) > 0
    assert wall < 30


@pytest.mark.skipif(not hasattr(os, "killpg"), reason="POSIX process groups required")
def test_la932_timeout_kills_entire_process_group(tmp_path):
    from scripts.transfer.extended import _spawn_timed
    pid_file = tmp_path / "grandchild.pid"
    child_src = (
        "import subprocess,sys,time;"
        "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(300)']);"
        "open(%r,'w').write(str(p.pid));"
        "time.sleep(300)" % str(pid_file)
    )
    t0 = time.perf_counter()
    rc, dt, peak, out, err = _spawn_timed([sys.executable, "-c", child_src], 2)
    wall = time.perf_counter() - t0
    assert err == b"timeout"
    assert rc is None and dt is None
    assert wall < 12
    assert pid_file.exists()
    grandchild = int(pid_file.read_text())
    # SIGKILL delivery is synchronous enough for process existence to be
    # gone by the time wait4 reaps the direct child, but an orphaned
    # grandchild is reaped by init asynchronously -- under load it can
    # linger as a zombie that still answers kill(pid, 0).  Poll briefly:
    # a genuinely detached survivor lives for its 300s sleep, while an
    # unreaped zombie disappears within scheduling delay (observed
    # 2026-12-12 on a loaded CI runner: single-shot probe raced the reap).
    alive = True
    for _ in range(50):
        try:
            os.kill(grandchild, 0)
        except ProcessLookupError:
            alive = False
            break
        time.sleep(0.1)
    if alive:
        try:
            os.kill(grandchild, 9)
        except ProcessLookupError:
            alive = False
    assert not alive, "timed-out direct child's grandchild survived the process-group boundary"



@pytest.mark.skipif(not os.path.isdir("/proc"), reason="Linux procfs required for process-group RSS")
def test_la932_peak_memory_includes_grandchildren():
    from scripts.transfer.extended import _spawn_timed
    child_src = (
        "import subprocess,sys,time;"
        "p=subprocess.Popen([sys.executable,'-c',"
        "'import time; x=b\"x\"*(48*1024*1024); time.sleep(0.6)']);"
        "time.sleep(1.0)"
    )
    rc, dt, peak, out, err = _spawn_timed([sys.executable, "-c", child_src], 5)
    assert rc == 0
    # Two Python interpreters alone are far below this threshold on the
    # measurement host; crossing it requires the 48MiB grandchild to be
    # included in the aggregate process-group sample.
    assert peak is not None and peak > 35000
