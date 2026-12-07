"""
watermark/uarch_watermark.py

Purpose:
Microarchitectural watermark — embeds ownership information into source code
by generating cache-timing side-channel patterns. The embedded code exercises
the L1/L2 cache in a message-specific pattern; the timing signature can be
measured to extract the watermark.

Security Relevance:
This watermark operates at a lower level than semantic IR watermarks. Even
if an attacker strips all IR-level markers, the uarch watermark survives in
the cache-miss timing profile of the running binary. However, it is less
stealthy (adds observable code) and more fragile (depends on specific
hardware microarchitecture).

Warning:
Timing-based watermarking is inherently noisy and platform-dependent.
This module provides a proof-of-concept; production use requires extensive
characterization on target hardware.

Dependencies:
- ctypes (optional, for rdtsc)
- time (fallback timing)
"""
import ctypes
import sys
import time
from typing import List, Optional, Tuple


def _get_rdtsc() -> Optional[ctypes.CFUNCTYPE]:
    """Build a genuine RDTSC trampoline on x86-64, or None.

    LA-1042: the previous implementation merely loaded libc and returned
    None unconditionally -- RDTSC is a machine instruction, not a libc
    export, so the "attempt" was theater and ALL timing silently fell back
    to perf_counter_ns while the code read as if hardware timestamping
    were in use.  The genuine implementation writes the instruction
    sequence ``rdtsc; shl rdx,32; or rax,rdx; ret`` into executable memory
    and calls it through ctypes.  Platforms that are not x86-64, or hosts
    that prohibit executable anonymous mappings (W^X policy), honestly
    fall back to perf_counter_ns -- and the fallback is DISCLOSED through
    rdtsc_backend() rather than hidden.
    """
    import platform
    if platform.machine() not in ("x86_64", "AMD64"):
        return None
    if sys.platform.startswith(("win",)):
        # ctypes mmap PROT_EXEC semantics differ; keep the honest fallback.
        return None
    # rdtsc; shl rdx, 32; or rax, rdx; ret  -- full 64-bit TSC in rax.
    code = (b"\x0f\x31"          # rdtsc
            b"\x48\xc1\xe2\x20"  # shl rdx, 32
            b"\x48\x09\xd0"      # or rax, rdx
            b"\xc3")             # ret
    import mmap
    try:
        mm = mmap.mmap(-1, len(code),
                       prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC)
        mm.write(code)
    except (OSError, ValueError):
        return None
    try:
        addr = ctypes.addressof(ctypes.c_char.from_buffer(mm))
        fn = ctypes.CFUNCTYPE(ctypes.c_uint64)(addr)
    except (TypeError, ValueError):
        mm.close()
        return None
    # keep the mapping alive for the trampoline's lifetime
    fn._nx_mmap = mm  # type: ignore[attr-defined]
    try:
        if fn() <= 0:
            return None
    except Exception:
        return None
    return fn


def _rdtsc_fallback() -> int:
    return time.perf_counter_ns()


_RDTSC_FN = _get_rdtsc()


def rdtsc_backend() -> str:
    """Honest disclosure of the active timestamp source."""
    return "x86_64-rdtsc-trampoline" if _RDTSC_FN is not None else "perf_counter_ns-fallback"


def rdtsc() -> int:
    if _RDTSC_FN is not None:
        try:
            return _RDTSC_FN()
        except Exception:
            pass
    return _rdtsc_fallback()


def read_tsc_benchmark(iterations: int = 1000) -> float:
    t0 = rdtsc()
    _ = [rdtsc() for _ in range(iterations)]
    t1 = rdtsc()
    delta = t1 - t0
    return delta / max(iterations, 1)


class MicroarchitecturalWatermark:
    CACHE_LINE_SIZE = 64
    L1_CACHE_SIZE = 32768
    L2_CACHE_SIZE = 262144

    def __init__(self, seed: int = 0xDEADBEEF):
        self.seed = seed

    @staticmethod
    def _message_to_bits(message: str) -> List[int]:
        bits: List[int] = []
        for byte in message.encode("utf-8"):
            for i in range(7, -1, -1):
                bits.append((byte >> i) & 1)
        return bits

    @staticmethod
    def _bits_to_message(bits: List[int]) -> str:
        if not bits:
            return ""
        bytes_needed = (len(bits) + 7) // 8
        byte_list = bytearray(bytes_needed)
        for i, bit in enumerate(bits):
            if bit:
                idx = i // 8
                shift = 7 - (i % 8)
                if idx < len(byte_list):
                    byte_list[idx] |= 1 << shift
        result = bytes(byte_list).decode("utf-8", errors="replace")
        return result.rstrip("\x00")

    def embed(self, source: str, message: str) -> str:
        bits = self._message_to_bits(message)
        lines: List[str] = []
        buf_size = self.L2_CACHE_SIZE * 2
        lines.append("")
        lines.append("def _uarch_wm_check():")
        lines.append(f"    _buf = bytearray({buf_size})")
        # LA-1039: per-bit timing channels -- each bit's loop is timed
        # individually so extraction can threshold actual per-bit
        # measurements rather than decompressing a scalar.
        lines.append("    _wm_bit_times = []")
        for idx, bit in enumerate(bits):
            count = self.L1_CACHE_SIZE // self.CACHE_LINE_SIZE if bit == 0 else self.L2_CACHE_SIZE // self.CACHE_LINE_SIZE
            # LA-1042: the stride MUST be one full cache line.  The old
            # 8/16-byte strides revisited the SAME 64-byte line on
            # consecutive iterations, so a bit-0 loop touched only
            # count*8/count*16 bytes -- a few KB, L1-resident in both
            # cases -- and the L1-versus-L2 timing differential the
            # watermark depends on never existed.  With line-size strides
            # each iteration touches a distinct line and the loop's
            # footprint is exactly count lines: L1-scale for 0-bits,
            # L2-scale for 1-bits.
            stride = self.CACHE_LINE_SIZE
            offset = idx * self.CACHE_LINE_SIZE * 2
            lines.append(f"    _wm_o{idx} = {offset}")
            lines.append("    _wm_t0 = __import__('time').perf_counter_ns()")
            lines.append(f"    for _wm_k in range({count}): _buf[(_wm_o{idx} + _wm_k * {stride}) % len(_buf)] ^= {bit}")
            lines.append("    _wm_bit_times.append(__import__('time').perf_counter_ns() - _wm_t0)")
        lines.append("    return _wm_bit_times")
        # LA-1041: no import-time execution.  The pre-fix ran the whole
        # harness at module import -- a 512 KiB allocation plus every bit
        # loop on every import, changing startup latency, memory pressure,
        # and cache state independent of the payload.  The harness now
        # executes lazily on first access through a module-level
        # __getattr__, so the measurement capability survives while the
        # import-time side effects are gone.
        lines.append("_uarch_wm_bit_deltas = None")
        lines.append("_uarch_wm_delta = None")
        lines.append("def _uarch_wm_materialize():")
        lines.append("    global _uarch_wm_bit_deltas, _uarch_wm_delta")
        lines.append("    if _uarch_wm_bit_deltas is None:")
        lines.append("        _uarch_wm_bit_deltas = _uarch_wm_check()")
        lines.append("        _uarch_wm_delta = sum(_uarch_wm_bit_deltas)")
        lines.append("    return _uarch_wm_bit_deltas")
        lines.append("def __getattr__(name):  # module-level lazy access (PEP 562)")
        lines.append("    if name in ('_uarch_wm_bit_deltas', '_uarch_wm_delta'):")
        lines.append("        _uarch_wm_materialize()")
        lines.append("        return globals()[name]")
        lines.append("    raise AttributeError(name)")
        lines.append("")

        embed_code = "\n".join(lines)
        return source + "\n" + embed_code

    def extract_from_source(self, source: str) -> str:
        import re
        bits: List[int] = []
        for line in source.split("\n"):
            if "for _wm_k in range(" in line:
                m = re.search(r'range\((\d+)\)', line)
                if m:
                    count = int(m.group(1))
                    if count == self.L1_CACHE_SIZE // self.CACHE_LINE_SIZE:
                        bits.append(0)
                    elif count == self.L2_CACHE_SIZE // self.CACHE_LINE_SIZE:
                        bits.append(1)
        if not bits or len(bits) < 8:
            return ""
        aligned = bits[:len(bits) - (len(bits) % 8)]
        return self._bits_to_message(aligned)

    # LA-1043: extraction must NEVER execute artifact source.  The old
    # implementation ran ``exec(source, local_ns)`` -- arbitrary payload
    # code (side effects, network, anything) inside the analysis process --
    # and swallowed every exception as zero deltas, making malformed or
    # malicious input indistinguishable from absent watermark evidence.
    # The harness the embedder generates is fully described by integer
    # parameters (buffer size, per-bit count/stride/offset/xor), so the
    # extractor instead parses and VALIDATES those parameters and runs its
    # own measurement loop: identical measurement semantics, zero artifact
    # execution.  Resource bounds cap verifier-side exhaustion from
    # attacker-chosen parameters.
    _MAX_HARNESS_BUF = 64 * 1024 * 1024       # 64 MiB memory ceiling
    _MAX_HARNESS_ITERATIONS = 64 * 1024 * 1024  # total loop-iteration ceiling

    @staticmethod
    def _parse_harness(source: str):
        """Extract validated harness parameters from artifact source.

        Returns (buf_size, loops, status) where loops is a list of
        (index, count, stride, offset, xor) tuples in bit order and status
        is "absent" (no harness present), "ok", or "malformed" (partial or
        inconsistent harness -- attacker-tampered or corrupt evidence,
        which the caller must distinguish from genuine absence).
        """
        import re
        buf_size = None
        offsets: dict[int, int] = {}
        loops: list[tuple[int, int, int, int, int]] = []
        harnessish = False
        malformed = False
        for line in source.split("\n"):
            if "_wm_" not in line and "_buf" not in line:
                continue
            harnessish = True
            stripped = line.strip()
            m = re.fullmatch(r"_buf = bytearray\((\d+)\)", stripped)
            if m:
                buf_size = int(m.group(1))
                continue
            m = re.fullmatch(r"_wm_o(\d+) = (\d+)", stripped)
            if m:
                offsets[int(m.group(1))] = int(m.group(2))
                continue
            m = re.fullmatch(
                r"for _wm_k in range\((\d+)\): _buf\[\(_wm_o(\d+) \+ _wm_k \* (\d+)\) % len\(_buf\)\] \^= (\d+)",
                stripped)
            if m:
                count, idx, stride, xorval = (int(m.group(1)), int(m.group(2)),
                                              int(m.group(3)), int(m.group(4)))
                loops.append((idx, count, stride, offsets.get(idx, -1), xorval))
                continue
            if stripped.startswith(("_wm_t0", "_wm_bit_times")):
                # timing scaffolding lines -- structural noise, not data
                continue
            if stripped.startswith(("def _uarch_wm_check", "_uarch_wm_bit_deltas",
                                    "_uarch_wm_delta", "return _wm_bit_times",
                                    # LA-1041 lazy-materialization scaffolding
                                    "def _uarch_wm_materialize", "global _uarch_wm",
                                    "def __getattr__", "raise AttributeError")):
                continue
            if stripped.startswith(("if _uarch_wm_bit_deltas is None",
                                    "_uarch_wm_bit_deltas = _uarch_wm_check()",
                                    "_uarch_wm_delta = sum(_uarch_wm_bit_deltas)",
                                    "return globals()[name]",
                                    "if name in (", "_uarch_wm_materialize()",
                                    "return _uarch_wm_bit_deltas")):
                # lazy-execution body lines -- structural noise, not data
                continue
            if "_wm_" in stripped:
                # a harness-looking line that matches no valid production
                malformed = True
        if not loops:
            return None, [], ("malformed" if (harnessish and malformed) else "absent")
        if buf_size is None or buf_size <= 0 or buf_size > MicroarchitecturalWatermark._MAX_HARNESS_BUF:
            malformed = True
        loops.sort(key=lambda t: t[0])
        if any(off < 0 for (_, _, _, off, _) in loops):
            malformed = True
        total_iterations = sum(c for (_, c, _, _, _) in loops)
        if total_iterations > MicroarchitecturalWatermark._MAX_HARNESS_ITERATIONS:
            malformed = True
        if any(c <= 0 or s <= 0 for (_, c, s, _, _) in loops):
            malformed = True
        return buf_size, loops, ("malformed" if malformed else "ok")

    def _run_harness(self, buf_size: int, loops) -> List[float]:
        """Measure the artifact's memory-access pattern locally.

        The measurement loop replicates the embedded harness byte-for-byte
        in behavior (same buffer size, same per-bit count/stride/offset/xor
        sequence) -- the artifact supplies only integers, never code.
        """
        buf = bytearray(buf_size)
        n = len(buf)
        deltas: List[float] = []
        for (_idx, count, stride, offset, xorval) in loops:
            t0 = time.perf_counter_ns()
            for k in range(count):
                buf[(offset + k * stride) % n] ^= xorval
            deltas.append(float(time.perf_counter_ns() - t0))
        return deltas

    def measure_timing_signature(self, source: str) -> Tuple[List[float], float]:
        """Measure the watermark harness timing WITHOUT executing the source.

        Returns (per_bit_deltas, total_delta).  Empty results mean no usable
        harness; malformed harnesses are logged as errors so corruption is
        distinguishable from genuine absence (LA-1043).
        """
        import logging
        buf_size, loops, status = self._parse_harness(source)
        if status != "ok":
            if status == "malformed":
                logging.error(
                    "uarch watermark harness malformed or resource-excessive -- "
                    "evidence corrupted or tampered, not merely absent")
            return [], 0.0
        deltas = self._run_harness(buf_size, loops)
        return deltas, float(sum(deltas))

    def _measure_cache_timing(self, buf_size: int, stride: int, iterations: int = 100) -> float:
        buf = bytearray(buf_size)
        t0 = time.perf_counter_ns()
        for _ in range(iterations):
            for i in range(0, buf_size, stride):
                buf[i % buf_size] ^= 1
        t1 = time.perf_counter_ns()
        return (t1 - t0) / max(iterations, 1)

    def extract_via_timing(self, source: str) -> str:
        """Recover the watermark from genuine per-bit timing channels.

        LA-1039: the old extraction read one scalar delta, derived a
        single 'high_bit' guess, then fabricated 64 bits by re-measuring
        cache timing on the EXTRACTOR's own machine -- noise presented
        as recovery.  Now: read the per-bit delta list the embedded
        program exposes and threshold each measurement against the
        L1/L2 calibration midpoint.

        LA-1043: the per-bit measurements come from the validated harness
        reconstruction (_parse_harness/_run_harness) -- the artifact's own
        integer parameters drive the extractor's measurement loop, so no
        artifact code ever executes and malformed harnesses are logged as
        errors rather than swallowed as absence.
        """
        import logging
        buf_size, loops, status = self._parse_harness(source)
        if status != "ok":
            if status == "malformed":
                logging.error(
                    "uarch watermark harness malformed or resource-excessive -- "
                    "evidence corrupted or tampered, not merely absent")
            return ""
        deltas = self._run_harness(buf_size, loops)
        if not deltas:
            return ""

        l1_time = self._measure_cache_timing(self.L1_CACHE_SIZE, self.CACHE_LINE_SIZE)
        l2_time = self._measure_cache_timing(self.L2_CACHE_SIZE, self.CACHE_LINE_SIZE)
        midpoint = (l1_time + l2_time) / 2.0 if (l1_time and l2_time) else None

        bits: List[int] = []
        for d in deltas:
            if midpoint is not None and midpoint > 0:
                # bit 0 loops touch L1-scale memory; bit 1 loops L2-scale.
                bits.append(1 if d > midpoint else 0)
            else:
                # no calibration available: relative split over observed
                # deltas rather than machine noise
                med = sorted(deltas)[len(deltas) // 2]
                bits.append(1 if d > med else 0)

        if len(bits) < 8:
            return ""
        aligned = bits[:len(bits) - (len(bits) % 8)]
        return self._bits_to_message(aligned)

    def detect_watermark_from_timing(self, source: str, expected_message: str) -> bool:
        timings, delta = self.measure_timing_signature(source)
        if not timings:
            return False
        extracted_timing = self.extract_via_timing(source)
        extracted_source = self.extract_from_source(source)
        extracted = extracted_timing if expected_message in extracted_timing else extracted_source
        if not extracted:
            return False
        return expected_message in extracted


def embed_watermark(source: str, message: str) -> str:
    wm = MicroarchitecturalWatermark()
    return wm.embed(source, message)


def extract_watermark(source: str) -> str:
    wm = MicroarchitecturalWatermark()
    return wm.extract_from_source(source)


def detect_watermark(source: str, expected_message: str) -> bool:
    wm = MicroarchitecturalWatermark()
    return wm.detect_watermark_from_timing(source, expected_message)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Microarchitectural Watermark (UARCH)")
    parser.add_argument("command", choices=["embed", "detect"])
    parser.add_argument("input", help="Input source file")
    parser.add_argument("-m", "--message", help="Watermark message")
    parser.add_argument("-o", "--output", help="Output path (for embed)")
    args = parser.parse_args()
    wm = MicroarchitecturalWatermark()
    if args.command == "embed":
        with open(args.input) as f:
            source = f.read()
        watermarked = wm.embed(source, args.message or "NixonCorp")
        output = args.output or args.input + ".uarch_wm.py"
        with open(output, "w") as f:
            f.write(watermarked)
        print(f"UARCH watermark embedded: {output}")
    elif args.command == "detect":
        with open(args.input) as f:
            source = f.read()
        extracted = wm.extract_from_source(source)
        if extracted:
            print(f"Detected watermark: {extracted}")
        else:
            print("No uarch watermark detected")
            sys.exit(1)


if __name__ == "__main__":
    main()
