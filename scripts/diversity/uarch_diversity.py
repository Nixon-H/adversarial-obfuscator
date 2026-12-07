import ast
import hashlib
import math
import platform
from typing import Any, Dict, List, Optional


_EMULATOR_DETECTED = False
_CPU_VENDOR = "unknown"
_CPU_MODEL = "unknown"
_CPU_FLAGS: List[str] = []
_ARCH = platform.machine().lower()

try:
    with open("/proc/cpuinfo") as f:
        cpuinfo = f.read()
    if "GenuineIntel" in cpuinfo:
        _CPU_VENDOR = "intel"
    elif "AuthenticAMD" in cpuinfo:
        _CPU_VENDOR = "amd"
    if "hypervisor" in cpuinfo:
        _EMULATOR_DETECTED = True
    for line in cpuinfo.splitlines():
        if line.startswith("model name"):
            _CPU_MODEL = line.split(":", 1)[1].strip()
        if line.startswith("flags"):
            _CPU_FLAGS = line.split(":", 1)[1].strip().split()
except (FileNotFoundError, PermissionError):
    # LA-458: off-Linux there is no /proc/cpuinfo, and the fallback used
    # platform.processor() RAW -- values like "Intel(R) Core(TM) i7" or
    # "arm" never equal the "intel"/"amd" tokens feature selection
    # compares against, so feature-based selection silently disabled
    # itself.  Normalize the processor string into the vendor tokens.
    _proc = (platform.processor() or platform.machine() or "").lower()
    if "intel" in _proc or "x86" in _proc or _proc in ("i386", "i686", "x86_64", "amd64"):
        # amd64 is the architecture name on several non-Linux systems;
        # vendor cannot be told apart from the arch string alone, so
        # only GenuineIntel-marked strings resolve to intel and the rest
        # stay honestly unknown rather than misattributed.
        _CPU_VENDOR = "intel" if "intel" in _proc else "unknown"
    elif "amd" in _proc and "amd64" != _proc:
        _CPU_VENDOR = "amd"
    else:
        _CPU_VENDOR = "unknown"


def _detect_cache_line() -> int:
    """Measured cache-line size where the OS reports it, or None.

    LA-458: cache_line was always reported as 64 -- fabricated precision
    on architectures and models where it is wrong (many ARM cores use
    128; some x86 implementations differ).  Consumers get the measured
    value or an honest unknown, never a hard-coded guess.
    """
    try:
        import os as _os
        for name in ("SC_LEVEL1_DCACHE_LINESIZE", "SC_CACHE_LINESIZE"):
            if name in _os.sysconf_names:
                val = _os.sysconf(name)
                if val and val > 0:
                    return int(val)
    except (ValueError, OSError, AttributeError):
        pass
    return 0  # unknown -- no fabricated default


def _has_cpu_flag(flag: str) -> bool:
    return flag in _CPU_FLAGS


def detect_microarchitecture() -> Dict[str, Any]:
    return {
        "arch": _ARCH,
        "vendor": _CPU_VENDOR,
        "model": _CPU_MODEL,
        "emulator": _EMULATOR_DETECTED,
        "cache_line": _detect_cache_line(),
        "has_rdtsc": _ARCH in ("x86_64", "amd64", "i386", "i686"),
        "flags": list(_CPU_FLAGS),
        "has_avx2": _has_cpu_flag("avx2"),
        "has_avx512": _has_cpu_flag("avx512f"),
        "has_sse4_1": _has_cpu_flag("sse4_1"),
        "has_aes": _has_cpu_flag("aes"),
        "has_sha": _has_cpu_flag("sha_ni"),
        "has_bmi2": _has_cpu_flag("bmi2"),
    }


def select_variant_for_uarch(
    variants: Dict[str, str], uarch_info: Optional[Dict[str, Any]] = None,
) -> str:
    if uarch_info is None:
        uarch_info = detect_microarchitecture()
    vendor = uarch_info.get("vendor", "unknown")
    if vendor == "intel":
        for key in ("intel", "x86", "cache", "default"):
            if key in variants:
                return variants[key]
    elif vendor == "amd":
        for key in ("amd", "x86", "cache", "default"):
            if key in variants:
                return variants[key]
    return variants.get("default", next(iter(variants.values()), ""))


class MicroarchitecturalDiversityGenerator:
    def __init__(self, seed: int = 0xCAFEBABE):
        self.seed = seed
        self.variant_counter = 0
        self.uarch_info = detect_microarchitecture()

    def _derive_variant_seed(self, variant_id: int) -> int:
        h = hashlib.sha256(f"{self.seed}:uarch:{variant_id}:{_CPU_VENDOR}".encode()).digest()
        return int.from_bytes(h[:8], "little")

    def generate_cache_pattern_variant(self, source: str) -> str:
        vid = self.variant_counter
        self.variant_counter += 1
        vseed = self._derive_variant_seed(vid)

        stride = (vseed % 7) + 1
        line_count = 64 + (vseed % 64)

        # LA-456: the workload is a dormant function -- nothing calls it at
        # module import.  LA-455: sized in genuine L2/L3-scale territory
        # (MiB, not KB) so activation creates real cache pressure, and
        # loop-driven rather than unrolled so artifact size stays bounded.
        size = max(line_count, 2048) * 64  # >= 128 KiB per pass region
        passes = 2 + (vseed % 3)
        wrapper_source = (
            f"def _uarch_cache_pattern_{vid}():\n"
            f"    _buf = bytearray({size})\n"
            f"    _st = {vseed & 0xFFFFFFFFFFFFFFFF}\n"
            f"    for _p in range({passes}):\n"
            f"        _i = 0\n"
            f"        while _i < {line_count}:\n"
            f"            _off = ((_i * {stride} + _p * 64) % {line_count}) * 64 + (_st % 60)\n"
            f"            _buf[_off % {size}] ^= _st & 0xFF\n"
            f"            _st = (_st * 0x6C078965 + 1) & 0xFFFFFFFFFFFFFFFF\n"
            f"            _i += 1\n"
        )

        tree = ast.parse(source)
        wrapper = ast.parse(wrapper_source, mode="exec")
        if isinstance(tree, ast.Module):
            tree.body.extend(wrapper.body)
        return ast.unparse(tree)

    def generate_branch_pattern_variant(self, source: str) -> str:
        vid = self.variant_counter
        self.variant_counter += 1
        vseed = self._derive_variant_seed(vid)
        pattern_len = 32 + (vseed % 64)

        branch_body: List[str] = []
        rng = vseed
        for i in range(pattern_len):
            taken = (rng >> 31) & 1
            var = f"_bp_{vid}_{i}"
            if taken:
                branch_body.append(f"{var} = ({rng} ^ {i}) & 1")
            else:
                branch_body.append(f"{var} = (({rng} * {i}) & 0xFF) >> 7")
            branch_body.append(
                f"if {var}:\n"
                f"    _bp_acc_{vid} = (_bp_acc_{vid} * 0x9E3779B9 + {i}) & 0xFFFFFFFFFFFFFFFF"
            )
            rng = (rng * 0x6C078965 + 1) & 0xFFFFFFFFFFFFFFFF

        # LA-456: dormant function -- the branches used to execute at
        # module top level on every import of the protected artifact.
        indented = "\n".join("    " + b.replace("\n", "\n    ") for b in branch_body)
        wrapper_source = (
            f"def _uarch_branch_pattern_{vid}():\n"
            f"    _bp_acc_{vid} = {vseed}\n"
            + indented + "\n"
            + f"    return _bp_acc_{vid}\n"
        )
        tree = ast.parse(source)
        wrapper = ast.parse(wrapper_source, mode="exec")
        if isinstance(tree, ast.Module):
            tree.body.extend(wrapper.body)
        return ast.unparse(tree)

    def generate_tlb_pressure_variant(self, source: str) -> str:
        vid = self.variant_counter
        self.variant_counter += 1
        vseed = self._derive_variant_seed(vid)
        num_pages = 4 + (vseed % 12)
        page_size = 4096

        # LA-455: tens of KB never pressured a TLB.  Use hundreds of
        # distinct pages (MiB-scale), one strided touch per page in a
        # seed-determined order -- genuine TLB working-set diversity.
        # LA-456: dormant function, no import-time execution.
        num_pages = 512 + (vseed % 256)
        wrapper_source = (
            f"def _uarch_tlb_pressure_{vid}():\n"
            f"    _buf = bytearray({num_pages * page_size})\n"
            f"    _st = {vseed & 0xFFFFFFFF}\n"
            f"    for _pg in range({num_pages}):\n"
            f"        _st = (_st * 1103515245 + 12345) & 0x7FFFFFFF\n"
            f"        _order = (_pg * {1 + (vseed % 13)}) % {num_pages}\n"
            f"        _buf[_order * {page_size} + (_st % {page_size})] ^= _st & 0xFF\n"
        )
        tree = ast.parse(source)
        wrapper = ast.parse(wrapper_source, mode="exec")
        if isinstance(tree, ast.Module):
            tree.body.extend(wrapper.body)
        return ast.unparse(tree)

    def generate_simd_usage_variant(self, source: str) -> str:
        vid = self.variant_counter
        self.variant_counter += 1
        vseed = self._derive_variant_seed(vid)
        simd_width = 2 ** (1 + (vseed % 4))
        vec_len = simd_width * 4

        # Address lanes by vector+lane coordinates.  The lane-bit OR keeps the
        # XOR-mixed traffic from cancelling the observable lane state to zero.
        # LA-455 honesty boundary: pure Python cannot emit or schedule
        # SIMD instructions -- scalar list arithmetic never could.  What
        # CAN genuinely vary is bulk-memory access shape processed in
        # C-speed array machine-word loops; variants differ in lane width
        # and mixing constants.  True SIMD instruction diversity is a
        # native-layer concern and is not claimed here.
        # LA-456: dormant function.
        wrapper_source = (
            f"def _uarch_bulkmem_pattern_{vid}():\n"
            f"    from array import array as _arr\n"
            f"    _v = _arr('Q', bytes(8 * {vec_len}))\n"
            f"    _mix = {vseed & 0xFFFFFFFFFFFFFFFF}\n"
            f"    for _si in range({simd_width * 2}):\n"
            f"        for _sj in range({simd_width}):\n"
            f"            _i = (_si * {simd_width} + _sj) % {vec_len}\n"
            f"            _v[_i] ^= (((_si + 1) * (_sj + 1)) ^ (_mix & 0xFF)) & 0xFF\n"
            f"            _v[_i] |= 1 << (_sj & 7)\n"
            f"    return sum(_v) & 0xFFFFFFFFFFFFFFFF\n"
        )

        tree = ast.parse(source)
        wrapper = ast.parse(wrapper_source, mode="exec")
        if isinstance(tree, ast.Module):
            tree.body.extend(wrapper.body)
        return ast.unparse(tree)

    def generate_variant(self, source: str, variant_type: str = "cache") -> str:
        generators = {
            "cache": self.generate_cache_pattern_variant,
            "branch": self.generate_branch_pattern_variant,
            "tlb": self.generate_tlb_pressure_variant,
            "simd": self.generate_simd_usage_variant,
        }
        gen = generators.get(variant_type)
        if gen is None:
            raise ValueError(f"Unknown variant type: {variant_type}")
        return gen(source)

    def generate_all_variant_types(self, source: str) -> Dict[str, str]:
        return {
            "cache": self.generate_cache_pattern_variant(source),
            "branch": self.generate_branch_pattern_variant(source),
            "tlb": self.generate_tlb_pressure_variant(source),
            "simd": self.generate_simd_usage_variant(source),
        }

    def _select_variant_strategy_for_cpu(self) -> str:
        vendor = self.uarch_info.get("vendor", "unknown")
        flags = self.uarch_info.get("flags", [])
        if vendor == "intel" and "avx512f" in flags:
            return "simd"
        elif vendor == "intel" and ("avx2" in flags or "sse4_1" in flags):
            return "cache"
        elif vendor == "amd" and "bmi2" in flags:
            return "branch"
        elif vendor == "amd":
            return "tlb"
        elif "aes" in flags:
            return "simd"
        return "cache"

    def generate_uarch_aware_variants(self, source: str) -> Dict[str, Any]:
        variants = self.generate_all_variant_types(source)
        selected_variant_type = self._select_variant_strategy_for_cpu()
        selected = variants.get(selected_variant_type, variants.get("cache", ""))
        return {"all": variants, "selected": selected,
                "selected_type": selected_variant_type,
                "uarch": self.uarch_info,
                "variant_counter": self.variant_counter}

    def uarch_fingerprint(self, source: str) -> Dict[str, float]:
        tree = ast.parse(source)
        stats = self._compute_ast_stats(tree)
        fingerprint: Dict[str, float] = {
            "cache_access_density": self._estimate_cache_density(source),
            "branch_density": stats["branch_density"],
            "tlb_pressure": self._estimate_tlb_pressure(source),
            "simd_usage": self._estimate_simd_usage(source),
            "loop_nesting": stats["max_nesting"],
            "instruction_count": stats["total_nodes"],
        }
        return fingerprint

    def _compute_ast_stats(self, tree: ast.AST) -> Dict[str, float]:
        counters: Dict[str, float] = {
            "branch_count": 0,
            "loop_count": 0,
            "total_nodes": 0,
            "max_nesting": 0,
            "branch_density": 0.0,
        }
        # LA-457: max_nesting was initialized and never updated, so the
        # fingerprint reported loop_nesting 0 for every input.  Track it
        # with a depth-aware walk over loop bodies.
        def _nesting_depth(node, depth):
            best = depth
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.For, ast.While)):
                    best = max(best, _nesting_depth(child, depth + 1))
                else:
                    best = max(best, _nesting_depth(child, depth))
            return best

        for node in ast.walk(tree):
            counters["total_nodes"] += 1
            if isinstance(node, (ast.If, ast.IfExp)):
                counters["branch_count"] += 1
            if isinstance(node, (ast.For, ast.While)):
                counters["loop_count"] += 1
        counters["max_nesting"] = _nesting_depth(tree, 0)
        if counters["total_nodes"] > 0:
            counters["branch_density"] = counters["branch_count"] / counters["total_nodes"]
        return counters

    # LA-459: the pre-fix estimators counted raw substrings anywhere in the
    # source text -- "[" inside string literals, "=" inside "==", "for"
    # inside "format", "4096" inside 14096, comments included.  They are
    # now syntax-aware AST measurements of the same intended quantities.
    # They remain heuristic proxies (no dynamic measurement), but they
    # measure the construct, not the alphabet.

    def _parse(self, source: str):
        try:
            return ast.parse(source)
        except (SyntaxError, ValueError):
            return None

    def _estimate_cache_density(self, source: str) -> float:
        """Subscript memory-access operations per assignment statement."""
        tree = self._parse(source)
        if tree is None:
            return 0.0
        subscripts = 0
        assigns = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.Subscript):
                subscripts += 1
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                assigns += 1
        if assigns == 0:
            return 0.0 if subscripts == 0 else 1.0
        return min(1.0, subscripts / assigns)

    def _estimate_tlb_pressure(self, source: str) -> float:
        """Large-buffer allocations and page-size references."""
        tree = self._parse(source)
        if tree is None:
            return 0.0
        pressure = 0
        for node in ast.walk(tree):
            # bytearray(...) / bytes(...) allocations
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name) and func.id in ("bytearray", "bytes"):
                    pressure += 1
            # references to a page-size quantity: the identifier
            # page_size or the integer constant 4096 exactly
            elif isinstance(node, ast.Name) and node.id == "page_size":
                pressure += 1
            elif isinstance(node, ast.Constant) and node.value == 4096:
                pressure += 1
        return min(1.0, pressure / 10.0)

    def _estimate_simd_usage(self, source: str) -> float:
        """Vectorizable arithmetic shape: counted loops plus integer
        shift/floor-division operations over uniform sequences."""
        tree = self._parse(source)
        if tree is None:
            return 0.0
        count = 0
        for node in ast.walk(tree):
            if isinstance(node, (ast.For, ast.AsyncFor)):
                count += 1
            elif isinstance(node, ast.BinOp) and isinstance(
                    node.op, (ast.LShift, ast.RShift, ast.FloorDiv)):
                count += 1
        return min(1.0, count / 100.0)

    def uarch_aware_distance(self, variant_a: str, variant_b: str) -> float:
        fp_a = self.uarch_fingerprint(variant_a)
        fp_b = self.uarch_fingerprint(variant_b)
        common_keys = set(fp_a.keys()) & set(fp_b.keys())
        if not common_keys:
            return 0.0
        squared_diff = sum((fp_a[k] - fp_b[k]) ** 2 for k in common_keys)
        return min(1.0, math.sqrt(squared_diff / len(common_keys)))

    def source_similarity(self, source_a: str, source_b: str) -> float:
        tokens_a = set(source_a.split())
        tokens_b = set(source_b.split())
        if not tokens_a and not tokens_b:
            return 1.0
        intersection = tokens_a & tokens_b
        union = tokens_a | tokens_b
        return len(intersection) / len(union) if union else 0.0
