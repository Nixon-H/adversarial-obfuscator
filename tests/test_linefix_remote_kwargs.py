"""LA-121 regression pins: Rust remote handlers must receive the signed
keyword arguments the protocol canonicalizes."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_handler_type_includes_kwargs():
    src = open(os.path.join(REPO, "relay", "src", "remote.rs")).read()
    idx = src.index("pub type Handler")
    block = src[idx:idx + 600]
    assert "serde_json::Map<String, serde_json::Value>" in block


def test_dispatch_passes_kwargs():
    src = open(os.path.join(REPO, "relay", "src", "remote.rs")).read()
    assert "handler(&request.args, &request.kwargs)" in src, \
        "dropping signed kwargs is the original defect"


def test_behavioral_kwargs_test_exists():
    src = open(os.path.join(REPO, "relay", "src", "remote.rs")).read()
    assert "fn handler_receives_signed_kwargs" in src
