"""
test_kernel_assist.py

Tests for Kernel-Assisted Execution: detector, memory guard, trace monitor, executor.

Test coverage:
- Positive tests verify kernel capabilities detection, memory protection, tracing, execution
- Negative tests verify missing /proc entries, bad syscalls, invalid addresses
"""
from __future__ import annotations

import ctypes
import mmap
import os
import sys
import tempfile


sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.kernel_assist.detector import (
    detect_kernel_capabilities,
    KernelCapabilities,
)
from scripts.kernel_assist.memory_guard import MemoryGuard
from scripts.kernel_assist.trace_monitor import TraceMonitor
from scripts.kernel_assist.executor import KernelAssistedExecutor


class TestDetector:
    """
    TestDetector
    
    Positive test cases for detector.
    """
    def test_detector_always_works(self):
        """detector runs without error even with no kernel features."""
        caps = detect_kernel_capabilities()
        assert isinstance(caps, KernelCapabilities)
        assert isinstance(caps.to_dict(), dict)
        assert len(caps.to_dict()) == 5

    def test_kernel_capabilities_dataclass(self):
        """dataclass works correctly."""
        caps = KernelCapabilities()
        assert caps.userfaultfd is False
        assert caps.seccomp is False
        assert caps.ebpf is False
        assert caps.memfd is False
        assert caps.mlock is False
        assert repr(caps) == "KernelCapabilities(available=['none'])"

        caps2 = KernelCapabilities(userfaultfd=True, mlock=True)
        assert caps2.userfaultfd is True
        assert caps2.mlock is True
        assert "userfaultfd" in repr(caps2)

        d = caps2.to_dict()
        assert d["userfaultfd"] is True
        assert d["mlock"] is True
        assert d["seccomp"] is False

    def test_kernel_capabilities_eq(self):
        caps1 = KernelCapabilities(True, False, False, False, False)
        caps2 = KernelCapabilities(True, False, False, False, False)
        caps3 = KernelCapabilities(False, False, False, False, False)
        assert caps1 == caps2
        assert caps1 != caps3
        assert caps1.__eq__("not a caps") is NotImplemented

    def test_detector_no_crash_on_missing_proc(self):
        """Negative: no crash when /proc entries are missing."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_proc = os.path.join(tmpdir, "proc")
            os.makedirs(fake_proc, exist_ok=True)
            # Use detector directly — it only reads /proc/sys/vm/unprivileged_userfaultfd
            # and /proc/self/status which are real paths. The try/except covers all.
            caps = detect_kernel_capabilities()
            assert isinstance(caps, KernelCapabilities)
            assert isinstance(caps.to_dict(), dict)

    def test_detector_no_crash_on_bad_syscall(self):
        """Negative: no crash when syscalls fail."""
        caps = detect_kernel_capabilities()
        assert isinstance(caps, KernelCapabilities)


class TestMemoryGuard:
    """
    TestMemoryGuard
    
    Positive test cases for memoryguard.
    """
    def test_memory_guard_fallback(self):
        """MemoryGuard works without kernel features."""
        caps = KernelCapabilities()
        guard = MemoryGuard(caps)
        assert guard.features == caps
        assert guard.features.userfaultfd is False
        guard.close()

    def test_memory_guard_protect(self):
        """Basic memory protection with ctypes-allocated buffer."""
        import mmap
        guard = MemoryGuard()
        try:
            buf = mmap.mmap(-1, 4096, prot=mmap.PROT_READ | mmap.PROT_WRITE,
                            flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS)
            addr = ctypes.addressof(ctypes.c_char.from_buffer(buf))
            result = guard.protect_region(addr, 64)
            assert isinstance(result, bool)
            buf.close()
        finally:
            guard.close()

    def test_memory_guard_context_manager(self):
        """Context manager exits cleanly even with exceptions."""
        raised = False
        try:
            with MemoryGuard() as guard:
                assert guard is not None
                raise ValueError("test exception")
        except ValueError:
            raised = True
        assert raised

    def test_memory_guard_lock_unlock(self):
        """lock/unlock memory gracefully."""
        guard = MemoryGuard(KernelCapabilities())
        assert guard.lock_memory() is False
        assert guard.unlock_memory() is True
        guard.close()

    def test_memory_guard_allocate_close(self):
        """Allocate and close without error."""
        guard = MemoryGuard()
        mv = guard.allocate_guarded_page()
        guard.close()
        # the allocation is not optional: a None here means the feature
        # is dead, and the old ``if mv is not None`` guard then asserted
        # nothing at all
        assert mv is not None
        assert guard._closed is True

    def test_memory_guard_double_close(self):
        """Close twice is safe."""
        guard = MemoryGuard()
        guard.close()
        guard.close()

    def test_memory_guard_allocate_guarded_page_valid(self):
        """allocate_guarded_page returns a valid page."""
        guard = MemoryGuard()
        mv = guard.allocate_guarded_page()
        assert mv is not None
        assert len(mv) == mmap.PAGESIZE
        guard.close()

    def test_memory_guard_protect_unprotect_roundtrip(self):
        """protect_region and unprotect_region roundtrip without error."""
        guard = MemoryGuard()
        buf = mmap.mmap(-1, 4096, prot=mmap.PROT_READ | mmap.PROT_WRITE,
                        flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS)
        addr = ctypes.addressof(ctypes.c_char.from_buffer(buf))
        result_protect = guard.protect_region(addr, 64)
        assert isinstance(result_protect, bool)
        result_unprotect = guard.unprotect_region(addr, 64)
        assert isinstance(result_unprotect, bool)
        buf.close()
        guard.close()

    def test_memory_guard_unaligned_address(self):
        """Unaligned addresses are aligned without error."""
        guard = MemoryGuard()
        result = guard.protect_region(0x123, 64)
        assert isinstance(result, bool)
        guard.close()

    def test_memory_guard_invalid_address(self):
        """Protecting invalid address returns False (no crash)."""
        guard = MemoryGuard()
        result = guard.protect_region(0x1, 4096)
        # the docstring's contract, pinned: the null page is never
        # mprotect-able, so this is False, not merely "a bool"
        assert result is False
        guard.close()

    def test_memory_guard_unprotect_no_crash(self):
        """Unprotect on non-existent region is safe."""
        guard = MemoryGuard()
        result = guard.unprotect_region(0xDEAD0000, 4096)
        assert isinstance(result, bool)
        guard.close()


class TestTraceMonitor:
    """
    TestTraceMonitor
    
    Positive test cases for tracemonitor.
    """
    def test_trace_monitor_detect_debugger(self):
        """TracerPid detection via /proc/self/status."""
        monitor = TraceMonitor()
        detected = monitor.detect_debugger()
        assert isinstance(detected, bool)
        monitor.close()

    def test_trace_monitor_read_memory_maps(self):
        """/proc/self/maps parsing."""
        monitor = TraceMonitor()
        maps = monitor.read_memory_maps()
        assert isinstance(maps, list)
        # a live Linux process always has memory mappings; an empty list
        # means the parse failed, and the old ``if maps:`` guard then
        # silently skipped every real assertion
        assert maps, "no memory mappings parsed from /proc/self/maps"
        entry = maps[0]
        assert "addr_start" in entry
        assert "addr_end" in entry
        assert "perms" in entry
        assert "pathname" in entry
        monitor.close()

    def test_trace_monitor_get_process_status(self):
        """/proc/self/status parsing."""
        monitor = TraceMonitor()
        status = monitor.get_process_status()
        assert isinstance(status, dict)
        # /proc/self/status always carries Name and Pid on Linux; the old
        # ``or len(status) >= 0`` disjunct was true for every dict.
        assert "Name" in status
        assert "Pid" in status
        monitor.close()

    def test_trace_monitor_trace_syscalls(self):
        """ptrace tracing gracefully handled."""
        monitor = TraceMonitor()
        result = monitor.trace_syscalls()
        assert isinstance(result, bool)
        monitor.close()

    def test_trace_syscalls_never_make_this_process_traceable(self):
        """The tracing entry point must not leave the caller under ptrace.

        PTRACE_TRACEME names the CALLING process as the tracee, so the
        caller stops at its next exec or signal and never resumes.  That
        froze this suite mid-run; CI reported it as exit 145 (128 + the
        stop signal).  The invariant is directly observable: TracerPid is
        unchanged by the call, and the call reports the no-op.
        """
        monitor = TraceMonitor()
        before = monitor.get_process_status().get("TracerPid", "0")
        assert monitor.trace_syscalls() is False
        after = monitor.get_process_status().get("TracerPid", "0")
        assert after == before
        monitor.close()

    def test_trace_monitor_context_manager(self):
        """Context manager works."""
        with TraceMonitor() as tm:
            assert isinstance(tm.detect_debugger(), bool)

    def test_trace_monitor_stop_tracing(self):
        """Stop tracing is safe."""
        monitor = TraceMonitor()
        assert monitor.stop_tracing() is True
        monitor.close()

    def test_trace_monitor_detect_debugger_tracerpid(self):
        """Verifies detect_debugger reads TracerPid correctly."""
        monitor = TraceMonitor()
        status = monitor.get_process_status()
        tracer_pid = status.get("TracerPid", "0")
        detected = monitor.detect_debugger()
        assert detected == (tracer_pid != "0")
        monitor.close()


class TestExecutor:
    """
    TestExecutor
    
    Positive test cases for executor.
    """
    def test_executor_is_available(self):
        """Always available."""
        ex = KernelAssistedExecutor()
        assert ex.is_available() is True

    def test_executor_fallback(self):
        """Plain execution always works."""
        ex = KernelAssistedExecutor()
        result = ex.execute_plain(lambda x: x + 1, 41)
        assert result == 42

    def test_mlock_genuinely_locks_future_pages(self):
        """LA-1486: kernel assistance was never proven. mlockall(MCL_FUTURE)
        is measurable in /proc/self/status: pages faulted after the lock
        count in VmLck, and munlockall returns them to zero. Measured on
        this host: faulting a 1MiB buffer moves VmLck 0 -> 1028 kB and
        unlock returns it to 0."""
        import pytest as _pytest
        import sys as _sys
        if not _sys.platform.startswith("linux"):
            _pytest.skip("VmLck verification needs /proc/self/status")
        if not os.path.exists("/proc/self/status"):
            _pytest.skip("/proc absent")
        mg = MemoryGuard()
        try:
            if not mg._caps.mlock:
                _pytest.skip("mlock unavailable on this kernel/cgroup")

            def vmlck():
                with open("/proc/self/status") as fh:
                    for line in fh:
                        if line.startswith("VmLck"):
                            return int(line.split()[1])
                return 0

            before = vmlck()
            if not mg.lock_memory():
                # mlockall(MCL_FUTURE) refusal is a permission question,
                # not a measurement one: environments with
                # RLIMIT_MEMLOCK=0 and no CAP_IPC_LOCK refuse outright
                # (the CI evidence hole of 2026-12-10 again).  Confirm
                # with an explicit single-page probe -- the same
                # discrimination the measurement path below already
                # uses -- before declaring the environment incapable.
                # A probe that succeeds while mlockall is refused is
                # NOT environmental: both calls share the same
                # permission checks, so that combination is a genuine
                # implementation failure and must still fail the test.
                import ctypes as _ct
                _libc_probe = _ct.CDLL(None, use_errno=True)
                _probe_buf = _ct.create_string_buffer(4096)
                _probe_addr = _ct.addressof(_probe_buf)
                _rc = _libc_probe.mlock(_ct.c_void_p(_probe_addr),
                                        _ct.c_size_t(4096))
                if _rc != 0:
                    _err = _ct.get_errno()
                    _pytest.skip(
                        "mlockall and explicit mlock both refused (errno "
                        "%d) -- locking is not permitted in this "
                        "environment at all" % _err)
                _libc_probe.munlock(_ct.c_void_p(_probe_addr),
                                    _ct.c_size_t(4096))
            assert mg.lock_memory() is True, (
                "mlockall refused while a single-page mlock succeeds -- "
                "the permission environment is fine, so this is an "
                "implementation failure")
            # The measurement allocation MUST be a fresh mmap, not a
            # bytearray: mlockall(MCL_FUTURE) only locks NEW mappings, and
            # glibc malloc serves large requests from mmap only below its
            # dynamically-adjusted threshold.  In a long-running pytest
            # process (the CI lane faults gigabytes before reaching this
            # test) the threshold is raised, a 512KiB bytearray comes out
            # of the pre-existing heap mapping -- which predates the
            # mlockall and is therefore never locked -- and the measurement
            # reads VmLck 0 -> 0 even though future-locking works fine.
            # Reproduced 2026-12-11: cold process 0 -> 516, warmed
            # allocator static, explicit mmap always +512.  mmap.mmap(-1)
            # is a brand-new mapping in every allocator state.
            import mmap as _mmap_mod
            buf = _mmap_mod.mmap(-1, 512 * 1024)
            for i in range(0, len(buf), 4096):
                buf[i] = 1
            locked = vmlck()
            if locked - before < 400:
                # Environment discrimination before crying defect: a
                # container with RLIMIT_MEMLOCK=0 can accept mlockall and
                # then honour nothing -- the syscall returns success and no
                # page ever counts in VmLck.  Probe with an explicit
                # single-page mlock, which has no future-flag subtlety:
                # if even that fails to move VmLck the environment neuters
                # locking entirely and there is nothing implementation-
                # specific left to measure.  Only when the explicit probe
                # DOES move VmLck is the missing future-lock a genuine
                # implementation failure.
                import ctypes as _ct
                probe = _ct.create_string_buffer(4096)
                addr = _ct.addressof(probe)
                libc = _ct.CDLL(None, use_errno=True)
                pre = vmlck()
                rc = libc.mlock(_ct.c_void_p(addr), _ct.c_size_t(4096))
                if rc != 0:
                    # The CI evidence hole (2026-12-10): an environment with
                    # RLIMIT_MEMLOCK=0 accepts mlockall(MCL_FUTURE) vacuously
                    # -- it is only a flag on future mappings -- while the
                    # explicit probe on EXISTING memory is refused outright
                    # (ENOMEM/EPERM).  The probe falling through to the assert
                    # is exactly backwards: an environment that refuses even
                    # one explicit page cannot validate future-locking at all.
                    _err = _ct.get_errno()
                    _pytest.skip(
                        "explicit mlock refused (errno %d) -- locking is not "
                        "permitted in this environment at all, so the "
                        "future-lock measurement is not meaningful" % _err)
                if rc == 0:
                    probe[0] = b"x"
                    post = vmlck()
                    libc.munlock(_ct.c_void_p(addr), _ct.c_size_t(4096))
                    if post - pre < 4:
                        _pytest.skip(
                            "kernel/cgroup neuters memory locking entirely "
                            "(explicit single-page mlock does not count in "
                            "VmLck) -- the future-lock measurement is not "
                            "meaningful in this environment")
                assert locked - before >= 400, (
                    "freshly faulted pages are NOT locked -- kernel assistance "
                    "is passive (VmLck %d -> %d)" % (before, locked))
            assert mg.unlock_memory() is True
            assert vmlck() <= before + 64, (
                "munlockall did not release the pages")
        finally:
            mg.close()

    def test_protect_region_denies_writes_in_a_subprocess(self, tmp_path):
        """LA-1486: memory protection must be proven by denial, not a
        boolean. A subprocess writing to protected memory must die; the
        write succeeding means protection is passive."""
        import subprocess
        import sys as _sys
        if not _sys.platform.startswith("linux"):
            import pytest as _pytest
            _pytest.skip("mprotect denial verification is linux-specific")
        probe = "import sys; sys.path.insert(0, '.')\nfrom scripts.kernel_assist.memory_guard import MemoryGuard\nimport ctypes\nmg = MemoryGuard()\nbuf = mg.allocate_guarded_page(4096)\nif buf is None:\n    print('alloc-unavailable'); raise SystemExit(3)\naddr = ctypes.addressof(ctypes.c_char.from_buffer(buf))\nif not mg.protect_region(addr, 4096):\n    print('protect-unavailable'); raise SystemExit(4)\nctypes.c_char.from_buffer(buf).value = b'X'\nprint('WRITE-SUCCEEDED-BAD')\n"
        probe_file = tmp_path / "probe.py"
        probe_file.write_text(probe)
        proc = subprocess.run([_sys.executable, str(probe_file)],
                              capture_output=True, text=True, timeout=30,
                              cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        if "protect-unavailable" in proc.stdout or "alloc-unavailable" in proc.stdout:
            import pytest as _pytest
            _pytest.skip("mprotect unavailable on this platform")
        assert "WRITE-SUCCEEDED-BAD" not in proc.stdout, (
            "write to protected memory SUCCEEDED -- protection is passive")
        assert proc.returncode != 0, (
            "the writing process survived a write to protected memory")

    def test_executor_supported_features(self):
        """Returns list."""
        ex = KernelAssistedExecutor()
        features = ex.supported_features()
        assert isinstance(features, list)
        assert all(isinstance(f, str) for f in features)

    def test_executor_execute_with_monitoring(self):
        """Monitored execution works (falls back gracefully)."""
        ex = KernelAssistedExecutor()
        result = ex.execute_with_monitoring(
            lambda a, b: a + b, 2, 3,
            enable_memory_guard=True,
            enable_tracing=True,
        )
        assert result == 5

    def test_executor_execute_with_monitoring_kwargs(self):
        """Monitored execution with kwargs."""
        ex = KernelAssistedExecutor()
        result = ex.execute_with_monitoring(
            lambda a, b=0: a + b, 10, b=32,
        )
        assert result == 42

    def test_executor_get_kernel_capabilities(self):
        """Returns KernelCapabilities."""
        ex = KernelAssistedExecutor()
        caps = ex.get_kernel_capabilities()
        assert isinstance(caps, KernelCapabilities)

    def test_executor_repr(self):
        """Repr works."""
        ex = KernelAssistedExecutor()
        r = repr(ex)
        assert "KernelAssistedExecutor" in r
        assert "features" in r
