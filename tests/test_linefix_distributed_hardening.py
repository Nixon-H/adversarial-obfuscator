"""LA-382/390/393/398/403/419/425 regression pins: distributed-systems hardening."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402


# ---- LA-382: dependency_graph package exports its promised API ----

def test_la382_package_export():
    from scripts.dependency_graph import DependencyGraphValidator, DependencyReport
    assert callable(DependencyGraphValidator)
    assert DependencyReport is not None
    import scripts.dependency_graph as pkg
    assert "DependencyGraphValidator" in pkg.__all__


# ---- LA-390: mmap placement is real memory, not arithmetic noise ----

def test_la390_share_ciphertext_lives_in_real_mappings():
    from scripts.dispersal.payload_dispersal import PayloadDispersal
    d = PayloadDispersal(seed=42)
    shares = d.disperse(b"scatter-check" * 40, num_shares=4, threshold=2)
    addrs = [s.mmap_addr for s in shares]
    assert all(isinstance(a, int) and a > 0 for a in addrs)
    assert len(set(addrs)) == len(addrs), "each share needs its own mapping"
    # Real page-aligned kernel-assigned addresses, not arithmetic series
    # off a fixed 0x7f000000000 base: the low 12 bits must be zero
    # (page aligned) and the addresses must not be the old fabricated form.
    assert all(a % 0x1000 == 0 for a in addrs)
    base = 0x7f000000000
    assert not all(base <= a < base + 0x1000000 for a in addrs), (
        "addresses still look like the old fabricated arithmetic series")


def test_la390_data_reads_through_mapping_and_destroy_wipes():
    from scripts.dispersal.payload_dispersal import PayloadDispersal
    d = PayloadDispersal(seed=42)
    shares = d.disperse(b"wipe-check" * 40, num_shares=3, threshold=2)
    victim = shares[0]
    first = victim.data
    assert len(first) > 0
    victim.destroy()
    with pytest.raises(ValueError, match="destroyed"):
        victim.data
    assert victim.mmap_addr is None
    # the surviving shares still read through their own mappings
    assert len(shares[1].data) == len(first)


def test_la390_roundtrip_through_mappings():
    from scripts.dispersal.payload_dispersal import PayloadDispersal
    payload = os.urandom(500)
    d = PayloadDispersal(seed=7)
    shares = d.disperse(payload, num_shares=5, threshold=3)
    assert d.reconstruct(shares[:3]) == payload


# ---- LA-393: shared-memory segments are per-execution unique ----

def test_la393_generation_differs_per_execution():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "distributed", "cross_process.py"),
               encoding="utf-8").read()
    assert "run_generation = os.urandom(8).hex()" in src
    assert 'f"{run_generation}_frag_' in src
    assert 'f"{run_generation}_result_' in src


def test_la393_repeated_executions_do_not_collide():
    from scripts.distributed.cross_process import CrossProcessBinder
    fragments = [(os.urandom(24), i) for i in range(2)]
    out1 = CrossProcessBinder().bind_and_execute(fragments)
    out2 = CrossProcessBinder().bind_and_execute(fragments)
    assert out1 and out2
    # no FileExistsError on the second run: reaching here is the evidence


def test_la393_segments_cleaned_after_execution():
    import scripts.distributed.cross_process as cp
    from multiprocessing.shared_memory import SharedMemory
    created = []
    real_write = cp.CrossProcessBinder._write_shm

    def spy(self, name, data):
        created.append(name)
        return real_write(self, name, data)

    cp.CrossProcessBinder._write_shm = spy
    try:
        binder = cp.CrossProcessBinder()
        binder.bind_and_execute([(os.urandom(24), 0)])
    finally:
        cp.CrossProcessBinder._write_shm = real_write
    assert created, "fixture must observe segment creation"
    for name in created:
        with pytest.raises(FileNotFoundError):
            SharedMemory(name=name, create=False)


# ---- LA-398: collect_shares_parallel uses the spawn context ----

def test_la398_pool_uses_module_spawn_context():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "distributed", "multi_binary.py"),
               encoding="utf-8").read()
    assert "with mp.Pool(" not in src, "default-context Pool is back"
    assert "_ctx().Pool(" in src
    from scripts.distributed.multi_binary import _ctx
    assert _ctx().get_start_method() == "spawn"


# ---- LA-403: idle connections cannot pin unbounded threads ----

def test_la403_read_timeout_configured_and_slot_cap():
    import scripts.distributed.remote_unlock as ru
    srv = ru.RemoteUnlockServer()
    assert srv.connection_timeout > 0
    assert srv.max_connections > 0
    import threading
    assert isinstance(srv._conn_slots, type(threading.BoundedSemaphore(1)))


def test_la403_overflow_connections_closed_at_accept():
    import socket
    import scripts.distributed.remote_unlock as ru
    srv = ru.RemoteUnlockServer()
    srv.max_connections = 1
    import threading as _t
    srv._conn_slots = _t.BoundedSemaphore(1)
    port = srv.start()
    try:
        idle = socket.create_connection(("127.0.0.1", port), timeout=5)
        try:
            # first connection occupies the single slot; the second must be
            # accepted-then-closed, not handed a thread.  Give the accept
            # loop a moment to schedule the first handler.
            time.sleep(0.4)
            probe = socket.create_connection(("127.0.0.1", port), timeout=5)
            probe.settimeout(4)
            try:
                probe.sendall(b"x")
                got = probe.recv(16)
            except (socket.timeout, ConnectionResetError, BrokenPipeError):
                got = b""
            finally:
                probe.close()
            assert got == b"", (
                "overflow connection must be closed without service, got %r" % got)
        finally:
            idle.close()
    finally:
        srv.stop()


def test_la403_idle_connection_times_out():
    import socket
    import scripts.distributed.remote_unlock as ru
    srv = ru.RemoteUnlockServer()
    srv.connection_timeout = 0.5
    port = srv.start()
    try:
        conn = socket.create_connection(("127.0.0.1", port), timeout=5)
        conn.settimeout(5)
        started = time.time()
        try:
            # never send anything; the server must close after the read timeout
            while True:
                chunk = conn.recv(16)
                if not chunk:
                    break
        except (ConnectionResetError, socket.timeout):
            pass
        elapsed = time.time() - started
        conn.close()
        assert elapsed < 4, (
            f"idle connection held the handler for {elapsed:.1f}s; "
            "read timeout is not in force")
    finally:
        srv.stop()


# ---- LA-419: MAC verification is constant-time everywhere (retrospective pin) ----

def test_la419_no_early_exit_mac_comparison():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "distributed", "fragment_migration.py"),
               encoding="utf-8").read()
    for line in src.splitlines():
        stripped = line.strip()
        if "mac" in stripped.lower() and ("!=" in stripped or "==" in stripped):
            assert "compare_digest" in stripped, (
                f"early-exit MAC comparison survived: {stripped}")
    assert "hmac.compare_digest(mac, expected_mac)" in src


# ---- LA-425: expired challenges are pruned ----

def test_la425_unanswered_challenges_do_not_accumulate():
    pytest.importorskip("cryptography")
    from scripts.distributed.dist_attestation import DistributedAttestation
    da = DistributedAttestation(num_nodes=3, challenge_timeout=0.2)
    for _ in range(10):
        assert da.create_challenge(0, 1) is not None
    pending_before = sum(len(v) for v in da._pending.values())
    assert pending_before >= 10
    time.sleep(0.3)
    # next creation triggers pruning of the expired backlog
    assert da.create_challenge(0, 1) is not None
    pending_after = sum(len(v) for v in da._pending.values())
    assert pending_after < pending_before, (
        f"expired challenges never pruned: {pending_before} -> {pending_after}")
    assert pending_after <= 2, "only fresh challenges may survive pruning"


def test_la425_prune_removes_empty_keys():
    pytest.importorskip("cryptography")
    from scripts.distributed.dist_attestation import DistributedAttestation
    da = DistributedAttestation(num_nodes=3, challenge_timeout=0.1)
    da.create_challenge(0, 1)
    time.sleep(0.2)
    da._prune_pending(time.time())
    assert sum(len(v) for v in da._pending.values()) == 0
    assert (0, 1) not in da._pending or not da._pending[(0, 1)]
