"""LA-929 regression pins: honest VM coverage measurement."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.extended import VM_COVERAGE_BASIS, vm_coverage

_WORKER = "def worker_a():\n    while _pc:\n        if _op:\n            pass\n        elif _op:\n            pass\n"
_DISPATCHER = "def _vm_dispatch():\n    while _pc:\n        if _op:\n            pass\n        elif _op:\n            pass\n"


def test_la929_dispatcher_excluded(tmp_path):
    vpath = tmp_path / "variant.py"
    vpath.write_text(_WORKER + "\n" + _DISPATCHER)
    res = vm_coverage("def add(x, y):\n    return x + y\n", str(vpath))
    assert res[0] == 1  # only the worker counts
    assert VM_COVERAGE_BASIS["surplus_marker_functions"] == 1


def test_la929_capped_at_eligible(tmp_path):
    vpath = tmp_path / "variant.py"
    vpath.write_text(_WORKER + "\n" + _WORKER.replace("worker_a", "worker_b") + "\n" + _WORKER.replace("worker_a", "worker_c"))
    res = vm_coverage("def add(x, y):\n    return x + y\n", str(vpath))
    assert res[0] <= res[1] if res[1] else True


def test_la929_basis_declared():
    assert VM_COVERAGE_BASIS["basis"] == "marker_text_estimate_not_identity_verified"
