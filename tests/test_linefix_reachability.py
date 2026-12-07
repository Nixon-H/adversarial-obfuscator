"""LA-785/786 regression pins: static resolution, content-inspected evidence."""
import os
import sys

sys.path.insert(0, ".")
from scripts.reachability.analyzer import ReachabilityAnalyzer


def _analyzer():
    return ReachabilityAnalyzer.__new__(ReachabilityAnalyzer)


def test_la785_static_resolution_no_error():
    a = _analyzer()
    chain = a.trace_import_chain("scripts.proofs.ir_smt")
    assert len(chain) > 0
    assert "ir_smt" in chain[0]


def test_la785_not_found_honest():
    a = _analyzer()
    chain = a.trace_import_chain("scripts.nonexistent_xyz_abc")
    assert any("NOT FOUND" in c or "not found" in c or "ERROR" in c for c in chain)


def _setup(tmp):
    rt = os.path.join(tmp, "runtime")
    ts = os.path.join(tmp, "tests")
    os.makedirs(rt)
    os.makedirs(ts)
    a = _analyzer()
    a._runtime_dir = rt
    a._tests_dir = ts
    return a, rt, ts


def test_la786_content_free_runtime_dropped(tmp_path):
    a, rt, _ = _setup(str(tmp_path))
    with open(os.path.join(rt, "widgetspin.rs"), "w") as f:
        f.write("// unrelated content\n")
    assert len(a.trace_runtime_path("widget_spin")) == 0


def test_la786_content_bearing_runtime_counts(tmp_path):
    a, rt, _ = _setup(str(tmp_path))
    with open(os.path.join(rt, "widgetspin.rs"), "w") as f:
        f.write("fn widget_spin_impl() {}\n")
    assert len(a.trace_runtime_path("widget_spin")) == 1


def test_la786_test_free_file_dropped(tmp_path):
    a, _, ts = _setup(str(tmp_path))
    with open(os.path.join(ts, "test_widgetspin.py"), "w") as f:
        f.write("def test_other():\n    pass\n")
    assert len(a.find_test_files("widget_spin")) == 0


def test_la786_real_test_counts(tmp_path):
    a, _, ts = _setup(str(tmp_path))
    with open(os.path.join(ts, "test_widgetspin.py"), "w") as f:
        f.write("def test_x():\n    widget_spin = 1\n    assert widget_spin\n")
    assert len(a.find_test_files("widget_spin")) == 1
