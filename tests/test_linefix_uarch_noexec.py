"""LA-1043: uarch watermark detection never executes artifact source, and
malformed evidence is distinguishable from absent evidence.

The old extraction ran ``exec(source, local_ns)`` -- arbitrary payload code
inside the analysis process, side effects included -- and swallowed every
exception as zero deltas, so malicious or malformed input was
indistinguishable from a genuinely absent watermark.  The root fix parses
and validates the harness integer parameters and runs the extractor's own
measurement loop: identical measurement semantics, zero artifact
execution, bounded resources, and error logging on malformed input.
"""
import logging
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.watermark.uarch_watermark import MicroarchitecturalWatermark


def _wm():
    return MicroarchitecturalWatermark()


def test_extraction_never_executes_artifact(tmp_path):
    canary = tmp_path / "canary"
    evil = "open(%r, 'w').write('pwned')\n" % str(canary)
    watermarked = _wm().embed(evil, "hi")
    assert "open(" in watermarked
    recovered = _wm().extract_via_timing(watermarked)
    assert not canary.exists(), \
        "artifact code executed during extraction -- the LA-1043 defect"
    assert "hi" in recovered, "exec-free extraction must still recover the watermark"


def test_measure_signature_never_executes_artifact(tmp_path):
    canary = tmp_path / "canary2"
    evil = "open(%r, 'w').write('pwned')\n" % str(canary)
    watermarked = _wm().embed(evil, "hi")
    timings, delta = _wm().measure_timing_signature(watermarked)
    assert not canary.exists()
    assert timings and delta > 0, "per-bit measurements must exist without exec"


def test_no_exec_anywhere_in_extraction_source():
    src = open(os.path.join(ROOT, "scripts/watermark/uarch_watermark.py"),
               encoding="utf-8").read()
    import ast
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "exec":
                raise AssertionError("exec() survives in the watermark module -- LA-1043")


def test_malformed_harness_logs_error_not_silent_absence(caplog):
    malformed = (
        "_wm_o0 = 0\n"
        "_buf = bytearray(1024)\n"
        "for _wm_k in range(512): _buf[(_wm_o1 + _wm_k * 64) % len(_buf)] ^= 1\n"
        "_wm_corrupt_extra = 1\n"
    )
    with caplog.at_level(logging.ERROR):
        assert _wm().extract_via_timing(malformed) == ""
    assert any("malformed" in r.getMessage() for r in caplog.records), \
        "corrupted evidence must surface as an error, not vanish as absence"


def test_genuine_absence_is_quiet(caplog):
    with caplog.at_level(logging.ERROR):
        assert _wm().extract_via_timing("x = 1\n") == ""
    assert not caplog.records, \
        "genuinely absent watermarks must not raise spurious errors"


def test_resource_excessive_harness_rejected(caplog):
    huge = (
        "_wm_o0 = 0\n"
        "_buf = bytearray(524288)\n"
        "for _wm_k in range(999999999): _buf[(_wm_o0 + _wm_k * 64) % len(_buf)] ^= 1\n"
    )
    import time
    t0 = time.perf_counter()
    with caplog.at_level(logging.ERROR):
        assert _wm().extract_via_timing(huge) == ""
    assert time.perf_counter() - t0 < 5, \
        "attacker-chosen iteration counts must be capped, not executed"
    assert caplog.records


def test_roundtrip_detection_exec_free(tmp_path):
    canary = tmp_path / "canary3"
    evil = "open(%r, 'w').write('pwned')\n" % str(canary)
    watermarked = _wm().embed(evil, "NixonCorp")
    assert _wm().detect_watermark_from_timing(watermarked, "NixonCorp") is True
    assert not canary.exists()
    clean = "def f():\n    return 42\n"
    assert _wm().detect_watermark_from_timing(clean, "NixonCorp") is False
