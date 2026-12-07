"""LA-614 regression pins: raw mprotect spans and failure diagnostics.

Pre-fix the helper rounded only the start down and passed the unadjusted
length, so coverage shifted backwards and the requested tail was omitted; every
error was then collapsed to an indistinguishable False.  These tests pin the
minimal enclosing-page span, exact ctypes ABI call shape, and loud diagnostics.
"""

import ctypes
import errno
import mmap

import pytest

import scripts.gpu.hybrid_protection as hp


def _protector():
    # The helper does not depend on initialized GPU state; avoiding the normal
    # constructor keeps these unit pins independent of host GPU probing.
    return hp.HybridProtector.__new__(hp.HybridProtector)


def test_page_span_includes_leading_offset_and_rounds_end_up():
    page = 4096
    base = 32 * page

    # One byte at offset 17 must cover the whole first page: the leading
    # 17 bytes are part of the length rather than subtracted from coverage.
    assert hp._mprotect_page_span(base + 17, 1, page) == (base, page)

    # Exactly reaching the next page boundary still occupies only one page.
    assert hp._mprotect_page_span(base + 17, page - 17, page) == (base, page)

    # One byte beyond that boundary requires the second page too; this is the
    # tail coverage the pre-fix length calculation omitted.
    assert hp._mprotect_page_span(base + 17, page - 16, page) == (base, 2 * page)

    # An already aligned request remains exact rather than growing by a page.
    assert hp._mprotect_page_span(base, page, page) == (base, page)


@pytest.mark.parametrize(
    "addr,size",
    [(-1, 1), (0, 0), (0, -1), (True, 1), (0, False), (1.5, 1), (0, "1")],
)
def test_page_span_rejects_malformed_ranges_loudly(addr, size):
    with pytest.raises((TypeError, ValueError)):
        hp._mprotect_page_span(addr, size, mmap.PAGESIZE)


def test_syscall_receives_exact_aligned_address_size_and_protection(monkeypatch):
    calls = []

    def fake_mprotect(addr, length, prot):
        calls.append((addr.value, length.value, prot.value))
        return 0

    monkeypatch.setattr(hp, "_mprotect_fn", fake_mprotect)
    page = mmap.PAGESIZE
    base = 8 * page
    addr = base + 123
    size = 2 * page  # crosses into a third page from this unaligned start
    expected_addr, expected_size = hp._mprotect_page_span(addr, size, page)

    assert _protector()._mprotect_segment(addr, size, 3) is True
    assert calls == [(expected_addr, expected_size, 3)]
    assert expected_addr == base
    assert expected_size == 3 * page


def test_kernel_rejection_raises_errno_diagnostic(monkeypatch):
    def failing_mprotect(_addr, _length, _prot):
        ctypes.set_errno(errno.EINVAL)
        return -1

    monkeypatch.setattr(hp, "_mprotect_fn", failing_mprotect)
    page = mmap.PAGESIZE
    addr = 4 * page + 11
    expected_addr, expected_size = hp._mprotect_page_span(addr, 25, page)

    with pytest.raises(OSError) as excinfo:
        _protector()._mprotect_segment(addr, 25, 1)

    err = excinfo.value
    assert err.errno == errno.EINVAL
    message = str(err)
    assert "mprotect failed" in message
    assert hex(expected_addr) in message
    assert hex(expected_addr + expected_size) in message
    assert "Invalid argument" in message


def test_unavailable_platform_entry_point_is_loud(monkeypatch):
    monkeypatch.setattr(hp, "_mprotect_fn", None)
    with pytest.raises(RuntimeError, match="mprotect is unavailable"):
        _protector()._mprotect_segment(mmap.PAGESIZE, 1, 1)


def test_invalid_prot_never_reaches_kernel(monkeypatch):
    calls = []

    def fake_mprotect(_addr, _length, _prot):
        calls.append(1)
        return 0

    monkeypatch.setattr(hp, "_mprotect_fn", fake_mprotect)
    for bad_prot in (-1, True, 1.25, 0x80000000):
        with pytest.raises((TypeError, ValueError)):
            _protector()._mprotect_segment(mmap.PAGESIZE, 1, bad_prot)
    assert calls == []


@pytest.mark.skipif(hp._mprotect_fn is None, reason="mprotect unavailable on this platform")
def test_real_dedicated_mapping_positive_control():
    """Exercise the real syscall against memory that owns the whole page.

    The request is deliberately offset inside a one-page anonymous mapping.  A
    correct implementation asks the kernel for exactly that whole page; the
    mapping is dedicated, so no unrelated heap bytes can be affected.
    """
    page = mmap.PAGESIZE
    mapping = mmap.mmap(-1, page)
    try:
        addr = ctypes.addressof(ctypes.c_char.from_buffer(mapping))
        prot = getattr(mmap, "PROT_READ", 1) | getattr(mmap, "PROT_WRITE", 2)
        assert _protector()._mprotect_segment(addr + 1, page - 1, prot) is True
    finally:
        mapping.close()


def test_no_diagnostic_swallowing_or_hardcoded_page_size_in_call_path():
    import inspect

    src = inspect.getsource(hp.HybridProtector._mprotect_segment)
    assert "except Exception" not in src
    assert "page_size = 4096" not in src
    assert "_mprotect_page_span(addr, size, mmap.PAGESIZE)" in src
    assert "ctypes.c_size_t(aligned_size)" in src
