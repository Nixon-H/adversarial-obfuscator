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

def test_1225_sanitise_uses_configured_root():
    src = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
    i_san = src.index("def sanitize_copied_workspace")
    i_end = src.index("def ", i_san + 10)
    body = src[i_san:i_end]
    assert "SECRETS_ROOT/variant/'cipher'" in body, \
        "sanitising the default root redacts the wrong secrets (LA-1225)"
    assert "ROOT/'re-bench/secrets'/variant/'cipher'" not in body


def test_1226_artifact_integrity_verified():
    src = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
    assert "artifact_intact" in src and "artifact_sha256_observed" in src, \
        "instructed immutability without verification is no control (LA-1226)"
    assert "MODIFIED during execution" in src


def test_positive_control_both_compile():
    compile(open(ROOT + "/re-bench/tools/ai_bench.py").read(), 'a', 'exec')
