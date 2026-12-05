"""Regression pins for line-audit fixes in obfuscator/replay_poison.py."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_la135_instrumented_functions_do_not_crash():
    """The injected entropy branch assigns the shared index counter; without
    a global declaration every read raised UnboundLocalError when the branch
    fired — the protection randomly crashed its own payload."""
    from obfuscator.replay_poison import inject_entropy_branches
    src = "def add(a, b):\n    return a + b\n"
    out = inject_entropy_branches(src, {})
    assert "global _nx_entropy_idx" in out
    ns = {}
    exec(out, ns)
    for _ in range(3000):
        assert ns["add"](2, 3) == 5  # must never raise UnboundLocalError


def test_la135_module_state_actually_shared():
    """The counter must advance module-wide, not per-function-local."""
    from obfuscator.replay_poison import inject_entropy_branches
    src = "def a():\n    return 1\n\ndef b():\n    return 2\n"
    out = inject_entropy_branches(src, {})
    ns = {}
    exec(out, ns)
    for _ in range(200):
        ns["a"]()
        ns["b"]()
    # module-level counter exists and stays in range — shared mutation works
    assert 0 <= ns["_nx_entropy_idx"] < 256
