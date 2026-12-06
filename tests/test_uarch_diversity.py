import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


SIMPLE_SRC = """
def add(a, b):
    return a + b

def main():
    x = 10
    y = 20
    result = add(x, y)
    print(result)
"""



def _exec_variant(code):
    ns = {}
    exec(compile(code, "<uarch-variant>", "exec"), ns)
    return ns


def _original_semantics_survive(ns):
    assert ns["add"](2, 3) == 5
    assert callable(ns["main"])


class TestMicroarchitecturalDiversity:
    """
    TestMicroarchitecturalDiversity
    
    Positive test cases for microarchitecturaldiversity.
    """
    def test_detect_microarchitecture(self):
        from scripts.diversity.uarch_diversity import detect_microarchitecture
        info = detect_microarchitecture()
        assert set(info) == {
            "arch", "vendor", "model", "emulator", "cache_line", "has_rdtsc",
            "flags", "has_avx2", "has_avx512", "has_sse4_1", "has_aes",
            "has_sha", "has_bmi2",
        }
        # LA-458: cache_line is measured via sysconf where the OS reports
        # it and honestly 0 (unknown) elsewhere -- never a hard-coded 64.
        import os as _os
        if "SC_LEVEL1_DCACHE_LINESIZE" in _os.sysconf_names:
            assert info["cache_line"] == _os.sysconf("SC_LEVEL1_DCACHE_LINESIZE")
        else:
            assert info["cache_line"] >= 0
        assert isinstance(info["flags"], list)
        assert info["arch"]
        assert info["vendor"]

    def test_select_variant_for_uarch(self):
        from scripts.diversity.uarch_diversity import select_variant_for_uarch
        variants = {"intel": "intel_code", "amd": "amd_code", "default": "default_code"}
        assert select_variant_for_uarch(variants, {"vendor": "intel"}) == "intel_code"
        assert select_variant_for_uarch(variants, {"vendor": "amd"}) == "amd_code"
        assert select_variant_for_uarch(variants, {"vendor": "arm"}) == "default_code"
        assert select_variant_for_uarch({}, {"vendor": "arm"}) == ""

    def test_generate_cache_pattern_variant(self, monkeypatch):
        import scripts.diversity.uarch_diversity as uarch
        monkeypatch.setattr(uarch, "_CPU_VENDOR", "intel")
        gen = uarch.MicroarchitecturalDiversityGenerator(seed=42)
        result = gen.generate_cache_pattern_variant(SIMPLE_SRC)
        assert "def _uarch_cache_pattern_0():" in result
        assert "_uarch_cache_pattern_0()" in result
        ns = _exec_variant(result)
        _original_semantics_survive(ns)
        assert callable(ns["_uarch_cache_pattern_0"])

    def test_generate_branch_pattern_variant(self, monkeypatch):
        import scripts.diversity.uarch_diversity as uarch
        monkeypatch.setattr(uarch, "_CPU_VENDOR", "intel")
        gen = uarch.MicroarchitecturalDiversityGenerator(seed=42)
        result = gen.generate_branch_pattern_variant(SIMPLE_SRC)
        # LA-456 honest contract: the branch pattern is a dormant function,
        # not module-level execution; invocation runs the pattern.
        assert "def _uarch_branch_pattern_0():" in result
        ns = _exec_variant(result)
        _original_semantics_survive(ns)
        assert "_bp_acc_0" not in ns, "no import-time execution"
        assert callable(ns["_uarch_branch_pattern_0"])
        assert isinstance(ns["_uarch_branch_pattern_0"](), int)

    def test_generate_tlb_pressure_variant(self, monkeypatch):
        import scripts.diversity.uarch_diversity as uarch
        monkeypatch.setattr(uarch, "_CPU_VENDOR", "intel")
        gen = uarch.MicroarchitecturalDiversityGenerator(seed=42)
        result = gen.generate_tlb_pressure_variant(SIMPLE_SRC)
        # LA-455/456 honest contract: dormant function with a working set
        # of hundreds of distinct pages (MiB-scale), not tens of KB.
        assert "def _uarch_tlb_pressure_0():" in result
        ns = _exec_variant(result)
        _original_semantics_survive(ns)
        assert "_tlb_buf_0" not in ns, "no import-time execution"
        ns["_uarch_tlb_pressure_0"]()

    def test_generate_simd_usage_variant(self, monkeypatch):
        import scripts.diversity.uarch_diversity as uarch
        monkeypatch.setattr(uarch, "_CPU_VENDOR", "intel")
        gen = uarch.MicroarchitecturalDiversityGenerator(seed=42)
        result = gen.generate_simd_usage_variant(SIMPLE_SRC)
        # LA-455/456 honest contract: dormant bulk-memory function using
        # machine-word array ops -- true SIMD instruction scheduling is
        # not claimed from pure Python.
        assert "def _uarch_bulkmem_pattern_0():" in result
        ns = _exec_variant(result)
        _original_semantics_survive(ns)
        assert "_simd_buf_0" not in ns, "no import-time execution"
        assert isinstance(ns["_uarch_bulkmem_pattern_0"](), int)

    def test_simd_usage_variant_actually_mutates_lanes(self, monkeypatch):
        import scripts.diversity.uarch_diversity as uarch
        monkeypatch.setattr(uarch, "_CPU_VENDOR", "intel")
        for seed in (0, 1, 2, 42, 99):
            gen = uarch.MicroarchitecturalDiversityGenerator(seed=seed)
            ns = _exec_variant(gen.generate_simd_usage_variant(SIMPLE_SRC))
            total = ns["_uarch_bulkmem_pattern_0"]()
            assert total != 0, f"bulk-memory lanes unmutated for seed {seed}"

    def test_generate_all_variant_types(self):
        from scripts.diversity.uarch_diversity import MicroarchitecturalDiversityGenerator
        gen = MicroarchitecturalDiversityGenerator(seed=42)
        variants = gen.generate_all_variant_types(SIMPLE_SRC)
        assert set(variants) == {"cache", "branch", "tlb", "simd"}
        assert len(variants) == 4

    def test_generate_uarch_aware_variants(self):
        from scripts.diversity.uarch_diversity import MicroarchitecturalDiversityGenerator
        gen = MicroarchitecturalDiversityGenerator(seed=42)
        result = gen.generate_uarch_aware_variants(SIMPLE_SRC)
        assert set(result) == {
            "all", "selected", "selected_type", "uarch", "variant_counter",
        }
        assert result["variant_counter"] == 4
        assert result["selected"] == result["all"][result["selected_type"]]
        assert result["uarch"] is gen.uarch_info

    def test_uarch_fingerprint(self):
        from scripts.diversity.uarch_diversity import MicroarchitecturalDiversityGenerator
        gen = MicroarchitecturalDiversityGenerator(seed=42)
        fp = gen.uarch_fingerprint(SIMPLE_SRC)
        assert fp == {
            "cache_access_density": 0.0,
            "branch_density": 0.0,
            "tlb_pressure": 0.0,
            "simd_usage": 0.0,
            "loop_nesting": 0,
            "instruction_count": 38,
        }

    def test_uarch_aware_distance(self):
        from scripts.diversity.uarch_diversity import MicroarchitecturalDiversityGenerator
        gen = MicroarchitecturalDiversityGenerator(seed=42)
        src2 = SIMPLE_SRC + "\n# extra comment\n"
        dist = gen.uarch_aware_distance(SIMPLE_SRC, src2)
        assert dist == 0.0

    def test_source_similarity(self):
        from scripts.diversity.uarch_diversity import MicroarchitecturalDiversityGenerator
        gen = MicroarchitecturalDiversityGenerator(seed=42)
        sim = gen.source_similarity("a b c", "a b d")
        assert sim == 0.5
        assert gen.source_similarity("", "") == 1.0
        assert gen.source_similarity("a", "b") == 0.0

    def test_variants_produce_valid_python(self):
        from scripts.diversity.uarch_diversity import MicroarchitecturalDiversityGenerator
        gen = MicroarchitecturalDiversityGenerator(seed=42)
        variants = gen.generate_all_variant_types(SIMPLE_SRC)
        for vtype, vcode in variants.items():
            try:
                ns = _exec_variant(vcode)
            except SyntaxError as e:
                pytest.fail(f"Variant {vtype} is not valid Python: {e}")
            _original_semantics_survive(ns)

    def test_different_seeds_different_variants(self):
        from scripts.diversity.uarch_diversity import MicroarchitecturalDiversityGenerator
        gen1 = MicroarchitecturalDiversityGenerator(seed=42)
        gen2 = MicroarchitecturalDiversityGenerator(seed=99)
        v1 = gen1.generate_cache_pattern_variant(SIMPLE_SRC)
        v2 = gen2.generate_cache_pattern_variant(SIMPLE_SRC)
        assert v1 != v2
