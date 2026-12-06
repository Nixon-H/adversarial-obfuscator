"""LA-1039: microarchitectural timing extraction recovers per-bit information.

The embedded program compressed all bit loops into one scalar
_uarch_wm_delta -- information-theoretically unrecoverable -- and
extraction fabricated 64 bits from the extractor's own machine noise.
Per-bit timing channels now: each bit loop timed individually, exposed
as a list, thresholded against calibration.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _wm():
    from scripts.watermark.uarch_watermark import MicroarchitecturalWatermark
    return MicroarchitecturalWatermark()


def test_embed_exposes_per_bit_channels():
    embedded = _wm().embed("def t(x):\n    return x\n", "ab")
    assert "_uarch_wm_bit_deltas" in embedded, \
        "scalar compression was LA-1039"
    assert "_wm_bit_times" in embedded


def test_roundtrip_recovers_message():
    embedded = _wm().embed("def t(x):\n    return x\n", "hi")
    assert _wm().extract_via_timing(embedded) == "hi"


def test_no_fabrication_on_empty_source():
    assert _wm().extract_via_timing("") == "", \
        "noise-driven fabrication was LA-1039"


def test_positive_control_extraction_thresholds_real_deltas():
    src = open(ROOT + "/scripts/watermark/uarch_watermark.py", encoding="utf-8").read()
    assert "deltas" in src and "_measure_cache_timing(count * self.CACHE_LINE_SIZE, stride, 10)" not in src, \
        "extraction must threshold embedded per-bit measurements, not re-measure noise"
