"""LA-1222/1224: tokenharbor readiness gate, guaranteed workspace cleanup."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
PROXY = open(ROOT + "/re-bench/tools/tokenharbor_unix_proxy.py", encoding="utf-8").read()


def test_1222_tokenharbor_gate_exists():
    assert "tokenharbor_redacting_proxy_ready" in SRC, \
        "tokenharbor secret jobs had no fail-closed gate (LA-1222)"
    assert "tokenharbor-runtime-secrets-blocked" in SRC


def test_1222_proxy_attests_readiness():
    assert "tokenharbor-proxy.ready" in PROXY and "redaction_count" in PROXY, \
        "the proxy must attest redaction readiness for the gate to judge"


def test_1224_finally_guarantees_cleanup():
    assert "finally:" in SRC and "LA-1224" in SRC, \
        "secret workspaces persisted when runs failed before sanitisation"
    i_finally = SRC.index("finally:")
    i_rmtree = SRC.index("shutil.rmtree(str(ws)", i_finally)
    assert i_rmtree > i_finally


def test_positive_control_compiles():
    compile(SRC, 'a', 'exec')
    compile(PROXY, 't', 'exec')
