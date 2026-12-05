"""LA-089 regression pins: port-entangled key derivation must actually
measure execution timing, not compute from public constants."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _src():
    return open(os.path.join(REPO, "runtime", "src", "port_entangle.rs")).read()


def test_measurement_actually_happens():
    src = _src()
    idx = src.index("pub fn derive_key_from_timing")
    block = src[idx:idx + 1400]
    assert "timing_test_loop" in block, \
        "the derivation must call the measuring loop — the original defect"


def test_quantized_not_full_precision():
    """Full-precision keying would be unreproducible even on genuine
    hardware; the high bits carry the emulation-class signal."""
    src = _src()
    idx = src.index("pub fn derive_key_from_timing")
    block = src[idx:idx + 1400]
    assert "0xffff_ffff_0000_0000" in block or "coarse" in block


def test_seed_still_mixes():
    src = _src()
    idx = src.index("pub fn derive_key_from_timing")
    block = src[idx:idx + 1400]
    assert "expected_timing_signature" in block
