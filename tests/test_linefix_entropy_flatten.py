"""LA-463/464/465/466 regression pins: honest entropy profile dilution."""
import subprocess
import sys

sys.path.insert(0, ".")
from scripts.entropy_flatten import EntropyAnalyzer, EntropyFlattener


def _gcc_binary(tmp_path):
    src = tmp_path / "t.c"
    src.write_text("int main(){return 0;}\n")
    exe = tmp_path / "t"
    r = subprocess.run(["gcc", str(src), "-o", str(exe)], capture_output=True)
    if r.returncode != 0:
        import pytest
        pytest.skip("gcc unavailable")
    return exe


def test_la464_chaff_deterministic_low_entropy():
    fl = EntropyFlattener(target_entropy=5.5)
    c1 = fl.generate_chaff_block(256)
    c2 = fl.generate_chaff_block(256)
    assert c1 == c2, "random bytes must never enter executable chaff"
    assert EntropyAnalyzer.compute_shannon_entropy(c1) < 4.0


def test_la464_no_random_bytes_in_module():
    src_txt = open("scripts/entropy_flatten.py").read()
    assert "os.urandom" not in src_txt, "module must not mix random bytes into executable content"


def test_la465_anomaly_detection_text_scoped(tmp_path):
    exe = _gcc_binary(tmp_path)
    an = EntropyAnalyzer()
    pages = an.find_anomalous_pages(str(exe))
    assert all(p % 4096 == 0 for p in pages)
    src_txt = open("scripts/entropy_flatten.py").read()
    fn = src_txt[src_txt.index("def find_anomalous_pages"):src_txt.index("def target_entropy")]
    assert "get_text_section" in fn, "must scope to the .text section"
    assert "page_entropy_map" not in fn, "must not apply text baseline to whole binary"


def test_la463_flattening_preserves_execution(tmp_path):
    import os
    exe = _gcc_binary(tmp_path)
    fl = EntropyFlattener(target_entropy=5.5)
    out = tmp_path / "t2"
    fl.flatten_binary(str(exe), str(out), {"tolerance": 0.3})
    assert out.stat().st_size >= exe.stat().st_size
    assert os.stat(str(out)).st_mode & 0o111, "output must preserve execute permission"
    r = subprocess.run([str(out)], capture_output=True)
    assert r.returncode == 0, "flattened binary must still execute"


def test_la466_iterative_allocation():
    src_txt = open("scripts/entropy_flatten.py").read()
    fn = src_txt[src_txt.index("def flatten_binary"):]
    assert "max_iterations" in fn
    assert "fraction" in fn
