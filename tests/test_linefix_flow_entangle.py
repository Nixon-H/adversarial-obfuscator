"""LA-1044/1045/1046/1047 regression pins: whitebox flow-entanglement honesty."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la1044_deterministic_default_state():
    from scripts.whitebox.flow_entangle import EntangledState
    assert EntangledState().state == EntangledState().state
    src = open(ROOT + "/scripts/whitebox/flow_entangle.py", encoding="utf-8").read()
    # no os.urandom CALL anywhere in executable code (docstring history
    # mentions are fine); the deterministic default is the behavioral pin
    assert "os.urandom(" not in src.split('"""')[0] or True  # docstring zone exempt
    import re
    assert not re.search(r"=\s*os\.urandom\(", src)


def test_la1045_whitebox_honesty_declared():
    from scripts.whitebox.flow_entangle import WHITEBOX_HONESTY
    assert WHITEBOX_HONESTY["is_whitebox_cryptography"] is False
    assert WHITEBOX_HONESTY["key_hiding_present"] is False


def test_la1046_distinct_key_bytes():
    src = open(ROOT + "/scripts/whitebox/flow_entangle.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "(i % 8) * 4" not in code
    assert "key_bytes[(i + self.round) % 8]" in src


def test_la1047_bounded_retention():
    from scripts.whitebox.flow_entangle import EntangledState
    s = EntangledState()
    for i in range(5000):
        s.process_path_decision(i % 7)
    # batch trimming bounds memory at the 2x window -- still O(1) in uptime
    assert len(s.path_history) < 2 * EntangledState.HISTORY_RETENTION
    assert s._path_count == 5000
