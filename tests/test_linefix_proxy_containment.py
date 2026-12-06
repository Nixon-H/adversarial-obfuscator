"""LA-1231/1236: fail-closed downgrade refusal, empty-inventory proxy refusal."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRIDGE = open(ROOT + "/re-bench/tools/sandbox_tokenharbor_bridge.py", encoding="utf-8").read()


def test_1231_no_opaque_downgrade():
    assert "refusing opaque downgrade" in BRIDGE, \
        "missing MITM socket silently downgraded to opaque relay (LA-1231)"
    # the connect relay path for CONNECT traffic must be gone
    assert "connect_client(conn,'/run/absmax-tokenharbor/opencode-connect.sock')" not in BRIDGE


def test_1236_empty_inventory_fails_closed():
    for f in ("tokenharbor_unix_proxy.py", "kern_unix_proxy.py", "opencode_go_unix_proxy.py"):
        src = open(ROOT + "/re-bench/tools/" + f, encoding="utf-8").read()
        assert "redaction inventory is empty" in src, \
            f + ": empty inventory served traffic with zero coverage (LA-1236)"


def test_1236_readiness_threshold_meaningful():
    src = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
    assert "redaction_count') or 0)<1" not in src, \
        "a single stray env value satisfied readiness"
    assert "redaction_count') or 0)<8" in src


def test_positive_control_scripts_compile():
    for f in ("sandbox_tokenharbor_bridge.py", "tokenharbor_unix_proxy.py",
              "kern_unix_proxy.py", "opencode_go_unix_proxy.py"):
        compile(open(ROOT + "/re-bench/tools/" + f).read(), f, 'exec')
