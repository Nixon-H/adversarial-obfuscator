from __future__ import annotations

import ctypes
import ctypes.util
import os

try:
    import ctypes  # noqa: F811

    _libc = ctypes.util.find_library("c")
    LIBC = ctypes.CDLL(_libc, use_errno=True) if _libc else None
except Exception:
    LIBC = None


class KernelCapabilities:
    """Runtime-detected kernel capabilities with fallback state."""

    __slots__ = ("userfaultfd", "seccomp", "ebpf", "memfd", "mlock")

    def __init__(
        self,
        userfaultfd: bool = False,
        seccomp: bool = False,
        ebpf: bool = False,
        memfd: bool = False,
        mlock: bool = False,
    ) -> None:
        self.userfaultfd = userfaultfd
        self.seccomp = seccomp
        self.ebpf = ebpf
        self.memfd = memfd
        self.mlock = mlock

    def to_dict(self) -> dict[str, bool]:
        return {
            "userfaultfd": self.userfaultfd,
            "seccomp": self.seccomp,
            "ebpf": self.ebpf,
            "memfd": self.memfd,
            "mlock": self.mlock,
        }

    def __repr__(self) -> str:
        active = [k for k, v in self.to_dict().items() if v]
        return f"KernelCapabilities(available={active or ['none']})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, KernelCapabilities):
            return NotImplemented
        return all(
            getattr(self, s) == getattr(other, s) for s in self.__slots__
        )


import platform as _platform


def _syscall_number(name: str) -> int | None:
    """Architecture-gated syscall numbers.

    LA-637: the pre-fix hard-coded x86-64 numbers with no architecture
    gate -- on aarch64 or any other architecture the probes invoked
    WRONG syscalls and reported capabilities of unrelated kernel
    interfaces.  Unknown architectures must not probe at all.
    """
    machine = _platform.machine().lower()
    tables = {
        "x86_64": {"userfaultfd": 323, "bpf": 321},
        "amd64": {"userfaultfd": 323, "bpf": 321},
        "aarch64": {"userfaultfd": 282, "bpf": 280},
        "arm64": {"userfaultfd": 282, "bpf": 280},
    }
    table = tables.get(machine)
    if table is None:
        return None
    return table.get(name)


def _check_userfaultfd() -> bool:
    """Check if userfaultfd is available at runtime."""
    uffd_path = "/proc/sys/vm/unprivileged_userfaultfd"
    try:
        if os.path.exists(uffd_path):
            with open(uffd_path) as f:
                val = f.read().strip()
            if val == "1":
                return True
        if not LIBC:
            return False
        SYS_userfaultfd = _syscall_number("userfaultfd")
        if SYS_userfaultfd is None:
            return False
        _syscall = getattr(LIBC, "syscall", None)
        if _syscall is None:
            return False
        _syscall.restype = ctypes.c_long
        # LA-637: userfaultfd(2) takes a flags argument -- the pre-fix
        # passed NOTHING, so the kernel read an uninitialized register
        # as flags and the probe result was garbage in both directions.
        _syscall.argtypes = (ctypes.c_long, ctypes.c_uint)
        ret = _syscall(SYS_userfaultfd, 0)
        if ret >= 0:
            os.close(ret)
            return True
        return False
    except Exception:
        return False


def _check_seccomp() -> bool:
    """Check if seccomp is available at runtime via prctl."""
    if not LIBC:
        return False
    try:
        PR_GET_SECCOMP = 21
        prctl = LIBC.prctl
        prctl.restype = ctypes.c_long
        prctl.argtypes = (ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong)
        # LA-637 honest semantics: PR_GET_SECCOMP reports the CURRENT
        # mode, not filter-install capability.  A negative return means
        # the kernel lacks seccomp entirely (support absent); zero or
        # positive means the kernel implements seccomp (support present).
        # Whether unprivileged filter installation is permitted is
        # additionally governed by no_new_privs and sysctl state, which
        # this probe cannot measure non-destructively -- consumers must
        # read this as kernel-support, not install-permission.
        ret = prctl(PR_GET_SECCOMP, 0, 0, 0, 0)
        return ret >= 0
    except Exception:
        return False


def _check_ebpf() -> bool:
    """Check if eBPF is available at runtime."""
    bpf_fs = "/sys/fs/bpf"
    try:
        if os.path.isdir(bpf_fs):
            return True
    except Exception:
        pass
    if not LIBC:
        return False
    try:
        NR_bpf = _syscall_number("bpf")
        if NR_bpf is None:
            return False
        # LA-637: errno capture requires a use_errno-enabled CDLL handle;
        # ctypes.get_errno() on the shared LIBC handle reads garbage.
        lib_errno = ctypes.CDLL(None, use_errno=True)
        _syscall = getattr(lib_errno, "syscall", None)
        if _syscall is None:
            return False
        _syscall.restype = ctypes.c_long
        _syscall.argtypes = (ctypes.c_long, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong)
        BPF_PROG_LOAD = 5
        ret = _syscall(NR_bpf, BPF_PROG_LOAD, None, 0)
        if ret >= 0:
            return True
        err = ctypes.get_errno()
        # ENOSYS/EINVAL mean the interface is absent or the probe itself
        # malformed; EPERM means present but permission-denied (capability
        # exists, privilege does not) -- honest reporting distinguishes.
        return err == 1  # EPERM: capability exists but not for this process
    except Exception:
        return False


def _check_memfd() -> bool:
    """Check if memfd_create is available."""
    if not LIBC:
        return False
    try:
        fn = getattr(LIBC, "memfd_create", None)
        if fn is not None:
            return True
    except Exception:
        pass
    try:
        os.memfd_create
        return True
    except AttributeError:
        pass
    return False


def _check_mlock() -> bool:
    """Check if mlock actually works for this process.

    LA-637: the pre-fix body was `try: return True` -- mlock was reported
    available whenever libc loaded, regardless of kernel support, cgroup
    policy, or RLIMIT_MEMLOCK.  The probe now performs a real non-destructive
    lock/unlock cycle on a small anonymous page: mmap one page, mlock it,
    munlock it, munmap it.  True means mlock genuinely succeeded.  HONEST
    BOUNDARY: this measures lock capability for small pages under current
    limits -- large-memory pinning may still fail at scale; it is evidence
    of mechanism availability, not unlimited capacity.
    """
    if not LIBC:
        return False
    try:
        if not hasattr(LIBC, "mlock") or not hasattr(LIBC, "munlock"):
            return False
        page_size = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
        # mmap one anonymous private page
        mmap_fn = LIBC.mmap
        mmap_fn.restype = ctypes.c_void_p
        mmap_fn.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                            ctypes.c_int, ctypes.c_int, ctypes.c_long)
        PROT_READ_WRITE = 0x1 | 0x2
        MAP_PRIVATE_ANON = 0x2 | 0x20
        addr = mmap_fn(None, page_size, PROT_READ_WRITE, MAP_PRIVATE_ANON, -1, 0)
        if addr in (None, ctypes.c_void_p(-1).value):
            return False
        try:
            mlock_fn = LIBC.mlock
            mlock_fn.restype = ctypes.c_int
            mlock_fn.argtypes = (ctypes.c_void_p, ctypes.c_size_t)
            ret = mlock_fn(ctypes.c_void_p(addr), page_size)
            if ret != 0:
                return False
            munlock_fn = LIBC.munlock
            munlock_fn.restype = ctypes.c_int
            munlock_fn.argtypes = (ctypes.c_void_p, ctypes.c_size_t)
            munlock_fn(ctypes.c_void_p(addr), page_size)
            # Probe the PRODUCTION mechanism, not a proxy for it
            # (2026-12-10): MemoryGuard.lock_memory() calls
            # mlockall(MCL_FUTURE), which can fail in containers whose
            # seccomp/cgroup policy admits single-page mlock but rejects
            # the process-wide future-lock -- the CI failure mode where
            # caps said available yet lock_memory returned False.  A
            # non-destructive mlockall(MCL_FUTURE)/munlockall cycle here
            # keeps the capability honest about what production will do.
            if hasattr(LIBC, "mlockall") and hasattr(LIBC, "munlockall"):
                mlockall_fn = LIBC.mlockall
                mlockall_fn.restype = ctypes.c_int
                mlockall_fn.argtypes = (ctypes.c_int,)
                if mlockall_fn(2) != 0:  # MCL_FUTURE
                    return False
                munlockall_fn = LIBC.munlockall
                munlockall_fn.restype = ctypes.c_int
                munlockall_fn.argtypes = ()
                munlockall_fn()
                return True
            return False
        finally:
            munmap_fn = LIBC.munmap
            munmap_fn.restype = ctypes.c_int
            munmap_fn.argtypes = (ctypes.c_void_p, ctypes.c_size_t)
            munmap_fn(ctypes.c_void_p(addr), page_size)
    except Exception:
        return False


def detect_kernel_capabilities() -> KernelCapabilities:
    """Detect available kernel features at runtime.

    Returns:
        KernelCapabilities with all features detected via try/except.
        Never raises an exception.
    """
    return KernelCapabilities(
        userfaultfd=_check_userfaultfd(),
        seccomp=_check_seccomp(),
        ebpf=_check_ebpf(),
        memfd=_check_memfd(),
        mlock=_check_mlock(),
    )
