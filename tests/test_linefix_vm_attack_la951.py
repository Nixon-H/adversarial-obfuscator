"""LA-951 regression pins: partial-map honesty in VM extraction."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.vm_dispatch import virtualize_source
from scripts.transfer import vm_attack as V

TOY = ("def f(n):\n    a = 0\n    for i in range(n):\n"
       "        a = a + i\n    return a\n")


def test_la951_extraction_surfaces_partial_map():
    code, _ = virtualize_source(TOY, seed=11, family="a")
    ext = V.extract(code)
    assert ext["ok"]
    assert "unmatched_total" in ext
    assert "partial_map" in ext
    assert ext["partial_map"] == (ext["unmatched_total"] > 0)


def test_la951_self_score_status_reflects_map():
    code, _ = virtualize_source(TOY, seed=11, family="a")
    s, npos, ntot, status = V.self_score(code)
    ext = V.extract(code)
    if ext["unmatched_total"] > 0:
        assert status == "partial-map"
    else:
        assert status == "ok"
