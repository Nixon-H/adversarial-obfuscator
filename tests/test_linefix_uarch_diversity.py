"""LA-455/456 regression pins: dormant activation, genuine pressure sizing."""
import re
import sys
import time

sys.path.insert(0, ".")
from scripts.diversity.uarch_diversity import MicroarchitecturalDiversityGenerator

BASE = "x = 1\nprint(x)\n"


def test_la456_cache_dormant_at_import():
    gen = MicroarchitecturalDiversityGenerator()
    v = gen.generate_cache_pattern_variant(BASE)
    ns = {}
    t0 = time.time()
    exec(compile(v, "<v>", "exec"), ns)
    assert time.time() - t0 < 0.5, "workload must not execute at import"
    assert any("_uarch_cache_pattern" in k for k in ns), "dormant function must exist"


def test_la456_all_variants_dormant():
    gen = MicroarchitecturalDiversityGenerator()
    for vtype in ("cache", "branch", "tlb", "simd"):
        v = gen.generate_variant(BASE, vtype)
        ns = {}
        t0 = time.time()
        exec(compile(v, "<v>", "exec"), ns)
        assert time.time() - t0 < 0.5, f"{vtype} executes at import"


def test_la455_cache_sized_in_cache_territory():
    gen = MicroarchitecturalDiversityGenerator()
    v = gen.generate_cache_pattern_variant(BASE)
    m = re.search(r"bytearray\((\d+)\)", v)
    assert m and int(m.group(1)) >= 131072, "cache working set must be cache-scale (>=128KiB)"


def test_la455_tlb_sized_in_page_territory():
    gen = MicroarchitecturalDiversityGenerator()
    v = gen.generate_tlb_pressure_variant(BASE)
    m = re.search(r"bytearray\((\d+)\)", v)
    assert m and int(m.group(1)) >= 2 * 1024 * 1024, "tlb working set must exceed TLB capacity"


def test_la455_simd_honestly_relabeled():
    gen = MicroarchitecturalDiversityGenerator()
    v = gen.generate_simd_usage_variant(BASE)
    assert "_uarch_bulkmem_pattern" in v
    assert "from array import array" in v, "bulk memory via C-speed array ops"


def test_la455_activation_positive_control():
    gen = MicroarchitecturalDiversityGenerator()
    v = gen.generate_cache_pattern_variant(BASE)
    ns = {}
    exec(compile(v, "<v>", "exec"), ns)
    fn = [ns[k] for k in ns if "_uarch_cache_pattern" in k][0]
    fn()  # must complete without error
