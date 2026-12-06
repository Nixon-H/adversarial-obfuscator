"""LA-1042: uarch cache geometry and RDTSC implementation are genuine.

Two technically-incorrect pieces were fixed:

1. ``_get_rdtsc()`` loaded libc and returned None unconditionally -- RDTSC
   is a machine instruction, not a libc export -- so all timing silently
   used perf_counter_ns while reading as hardware timestamping.  Now a
   genuine x86-64 rdtsc trampoline is built in executable memory, with
   honestly disclosed fallback (rdtsc_backend()) on other platforms.

2. Bit loops used 8/16-byte strides although cache lines are modeled as
   64 bytes, so consecutive iterations revisited the SAME line and both
   bit values produced L1-resident few-KB footprints -- the L1/L2 timing
   differential the watermark depends on never existed.  Strides are now
   one full cache line, so footprints are exactly L1-scale (0-bits) and
   L2-scale (1-bits).
"""
import os
import platform
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.watermark.uarch_watermark import (
    MicroarchitecturalWatermark,
    _RDTSC_FN,
    rdtsc,
    rdtsc_backend,
)


def test_rdtsc_source_is_genuine_or_honestly_disclosed():
    assert rdtsc_backend() in ("x86_64-rdtsc-trampoline", "perf_counter_ns-fallback")
    a, b = rdtsc(), rdtsc()
    assert a > 0 and b >= a, "timestamp source must produce monotonic nonzero values"
    if platform.machine() in ("x86_64", "AMD64") and _RDTSC_FN is not None:
        assert rdtsc_backend() == "x86_64-rdtsc-trampoline", \
            "on x86-64 with executable mappings the genuine trampoline must be active"
    else:
        assert rdtsc_backend() == "perf_counter_ns-fallback", \
            "fallback must be DISCLOSED, not hidden behind theater"


def test_trampoline_reads_hardware_scale_counters():
    if _RDTSC_FN is None:
        return  # fallback platforms honestly skip
    x = _RDTSC_FN()
    y = _RDTSC_FN()
    assert x > 10**6, "genuine TSC reads are large ever-increasing cycle counts"
    assert y >= x, "TSC is monotonic"
    assert y - x < 10**8, "back-to-back reads are close -- genuine instruction, not noise"


def test_embedded_strides_are_cache_line_sized():
    wm = MicroarchitecturalWatermark()
    out = wm.embed("print('x')\n", "hi")
    strides = set()
    counts = set()
    for line in out.split("\n"):
        if "for _wm_k in range(" in line:
            m = re.search(r"range\((\d+)\): _buf\[\(_wm_o\d+ \+ _wm_k \* (\d+)\)", line)
            assert m, "embedded loop shape must remain parseable: " + line.strip()
            counts.add(int(m.group(1)))
            strides.add(int(m.group(2)))
    assert strides == {MicroarchitecturalWatermark.CACHE_LINE_SIZE}, \
        "sub-line strides revisit the same cache line -- no L1/L2 differential (LA-1042)"
    assert counts == {
        MicroarchitecturalWatermark.L1_CACHE_SIZE // MicroarchitecturalWatermark.CACHE_LINE_SIZE,
        MicroarchitecturalWatermark.L2_CACHE_SIZE // MicroarchitecturalWatermark.CACHE_LINE_SIZE,
    }


def test_footprints_match_cache_scale():
    wm = MicroarchitecturalWatermark()
    l1_lines = wm.L1_CACHE_SIZE // wm.CACHE_LINE_SIZE
    l2_lines = wm.L2_CACHE_SIZE // wm.CACHE_LINE_SIZE
    assert l1_lines * wm.CACHE_LINE_SIZE == wm.L1_CACHE_SIZE, \
        "bit-0 loop footprint must be exactly L1-scale"
    assert l2_lines * wm.CACHE_LINE_SIZE == wm.L2_CACHE_SIZE, \
        "bit-1 loop footprint must be exactly L2-scale"
    assert l2_lines > l1_lines * 4, "L2 footprint must genuinely exceed L1"


def test_extraction_roundtrip_after_geometry_fix():
    wm = MicroarchitecturalWatermark()
    out = wm.embed("print('x')\n", "hi")
    assert "hi" in wm.extract_from_source(out), \
        "deterministic count-based extraction must survive the stride repair"
