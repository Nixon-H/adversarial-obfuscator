"""LA-234 regression pins: runtime-key authentication failure exits non-zero —
a tampered or wrongly-keyed artifact must never report success status to
orchestrators and operators. Silence about the failure MODE is preserved;
the status itself is honest."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest


def test_emitted_gate_exits_nonzero():
    src = open(os.path.join(os.path.dirname(__file__), "..", "obfuscator", "core", "pipeline.py")).read()
    lines = [l for l in src.splitlines() if "runtime_check_code" in l and "fromhex" in l and "sys.exit" in l]
    assert lines, "emitted runtime check not found"
    assert "sys.exit(1)" in lines[0]
    assert "sys.exit(0)" not in lines[0]


def test_gate_behavior_on_mismatch():
    code = "if globals().get('_RUNTIME_KEY') != bytes.fromhex('aa'*16): import sys; sys.exit(1)"
    with pytest.raises(SystemExit) as exc_info:
        exec(compile(code, "<g>", "exec"), {})
    assert exc_info.value.code == 1


def test_gate_behavior_on_match():
    key = "aa" * 16
    code = "if globals().get('_RUNTIME_KEY') != bytes.fromhex('%s'): import sys; sys.exit(1)" % key
    ns = {"_RUNTIME_KEY": bytes.fromhex(key)}
    exec(compile(code, "<g>", "exec"), ns)  # must NOT raise
