"""LA-193 regression pins: a parameter named `range` refuses virtualization
instead of silently miscompiling, while ordinary range loops virtualize."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_parameter_named_range_refused():
    from obfuscator.vm_dispatch import virtualize_source
    src = "def f(range):\n    total = 0\n    for i in range(3):\n        total += i\n    return total\n"
    _, stats = virtualize_source(src, seed=1)
    assert stats.get("virtualized", 0) == 0
    assert stats.get("skipped", 0) == 1


def test_ordinary_range_loop_still_virtualizes():
    from obfuscator.vm_dispatch import virtualize_source
    src = "def f():\n    total = 0\n    for i in range(3):\n        total += i\n    return total\n"
    _, stats = virtualize_source(src, seed=1)
    assert stats.get("virtualized", 0) == 1


def test_body_assigned_range_refused():
    from obfuscator.vm_dispatch import virtualize_source
    src = "def f():\n    range = len\n    total = 0\n    for i in range(3):\n        total += i\n    return total\n"
    _, stats = virtualize_source(src, seed=1)
    assert stats.get("virtualized", 0) == 0
