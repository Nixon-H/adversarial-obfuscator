"""LA-090 regression pins: CPUID family/model must classify the correct
microarchitecture."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _src():
    return open(os.path.join(REPO, "runtime", "src", "port_entangle.rs")).read()


def test_tiger_lake_variant_exists():
    src = _src()
    assert "IntelTigerLake" in src


def test_models_140_142_are_tiger_lake():
    """140/141/142 are Tiger Lake silicon — Raptor Lake is 183/186/191."""
    src = _src()
    idx = src.index("(6, 140)")
    line = src[idx:idx + 90]
    assert "IntelTigerLake" in line
    assert "IntelRaptorLake" not in line


def test_raptor_lake_models_correct():
    src = _src()
    idx = src.index("(6, 183)")
    line = src[idx:idx + 80]
    assert "IntelRaptorLake" in line


def test_matches_exhaustive():
    """Every match over CpuGeneration must handle the new variant."""
    src = _src()
    assert src.count("IntelTigerLake") >= 3  # enum + cpuid + port config
