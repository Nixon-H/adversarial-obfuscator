"""LA-887/888 regression pins: silent-fallback detection completeness."""
import sys

sys.path.insert(0, ".")
from scripts.silent_fallback.detector import SilentFallbackDetector


def _probe(tmp_path, src_text):
    probe_dir = tmp_path / "scan"
    probe_dir.mkdir(exist_ok=True)
    for child in probe_dir.iterdir():
        child.unlink()
    (probe_dir / "probe.py").write_text(src_text)
    d = SilentFallbackDetector(scan_root=str(probe_dir))
    res = d.detect_silent_fallbacks()
    out = []
    for _path, items in res["findings"].items():
        out.extend(items)
    return out


def test_la888_nested_raise_still_silent(tmp_path):
    f = _probe(tmp_path, "try:\n    risky()\nexcept Exception:\n    def helper():\n        raise ValueError()\n    x = 1\n")
    assert f and f[0]["classification"] == "silent"


def test_la888_direct_raise_reported(tmp_path):
    f = _probe(tmp_path, "try:\n    risky()\nexcept Exception:\n    raise\n")
    assert f and f[0]["classification"] == "reported"


def test_la888_dead_branch_still_silent(tmp_path):
    f = _probe(tmp_path, "try:\n    risky()\nexcept Exception:\n    if False:\n        raise ValueError()\n    pass\n")
    assert f and f[0]["classification"] == "silent"


def test_la887_baseexception_detected(tmp_path):
    f = _probe(tmp_path, "try:\n    risky()\nexcept BaseException:\n    pass\n")
    assert f and f[0]["classification"] == "silent"


def test_la887_tuple_exception_detected(tmp_path):
    f = _probe(tmp_path, "try:\n    risky()\nexcept (ValueError, Exception):\n    pass\n")
    assert len(f) >= 1
