"""LA-091 regression pins: the folded timing check must tolerate noise,
not require exact equality of live timer measurements."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _src():
    return open(os.path.join(REPO, "runtime", "src", "timing.rs")).read()


def test_check_takes_tolerance():
    src = _src()
    assert "pub fn folded_timing_check(reference_48: u64, tolerance_48: u64)" in src


def test_no_exact_equality_semantics():
    """The acc==0 exact-equality fold comparison is gone."""
    src = _src()
    idx = src.index("pub fn folded_timing_check")
    block = src[idx:idx + 1800]
    assert "acc == 0" not in block
    assert "tolerance" in block


def test_calibration_measures_variance():
    """Calibration must sample repeatedly and derive the band from observed
    spread — a single sample can never represent a noisy measurement."""
    src = _src()
    assert "pub fn calibrate_folded_reference() -> (u64, u64)" in src
    idx = src.index("pub fn calibrate_folded_reference")
    block = src[idx:idx + 1200]
    assert "SAMPLES" in block and "max_dev" in block


def test_behavioral_properties_in_crate():
    src = _src()
    assert "folded_check_passes_after_own_calibration" in src
    assert "folded_check_rejects_far_references" in src
