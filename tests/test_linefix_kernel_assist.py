"""LA-637/LA-638: kernel capability detection and userfaultfd correctness.

LA-637: x86-64 syscall numbers with no arch gate; userfaultfd probed
with no flags argument; seccomp semantics misreported; eBPF errno read
from a handle that never captured it.  LA-638: monitoring opened the
nonexistent /dev/userfaultfd, used the wrong register ioctl number,
and reported active regardless of registration failure.  Now:
arch-gated numbers, correct argument shapes, errno-aware probes,
syscall-created fd, validated registration.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_arch_gated_syscall_numbers():
    from scripts.kernel_assist.detector import _syscall_number
    import platform
    machine = platform.machine().lower()
    nr = _syscall_number("userfaultfd")
    if machine in ("x86_64", "amd64"):
        assert nr == 323
    elif machine in ("aarch64", "arm64"):
        assert nr == 282
    # unknown architectures must not fabricate numbers
    assert _syscall_number("nonexistent_syscall") is None


def test_uffd_probe_passes_flags():
    src = open(ROOT + "/scripts/kernel_assist/detector.py", encoding="utf-8").read()
    assert "_syscall(SYS_userfaultfd, 0)" in src, \
        "userfaultfd requires a flags argument -- the shapeless probe was garbage"


def test_ebpf_errno_aware():
    src = open(ROOT + "/scripts/kernel_assist/detector.py", encoding="utf-8").read()
    assert "use_errno=True" in src


def test_no_device_node_interface():
    src = open(ROOT + "/scripts/kernel_assist/memory_guard.py", encoding="utf-8").read()
    assert 'os.open("/dev/userfaultfd"' not in src, \
        "the device node does not exist -- the syscall creates the fd"


def test_kernel_correct_register_ioctl():
    src = open(ROOT + "/scripts/kernel_assist/memory_guard.py", encoding="utf-8").read()
    assert "0xC020AA00" in src
    assert "0xC018AA01" not in src


def test_zero_registration_not_active():
    src = open(ROOT + "/scripts/kernel_assist/memory_guard.py", encoding="utf-8").read()
    assert "registered == 0" in src
    assert "honestly inactive" in src


def test_monitor_returns_bool():
    from scripts.kernel_assist.memory_guard import MemoryGuard
    mg = MemoryGuard()
    result = mg.monitor_execution(lambda m: None)
    assert isinstance(result, bool)
