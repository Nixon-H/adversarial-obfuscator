"""LA-128 regression pins: hostguard binding is one-shot with baseline-entry
semantics — additions tolerated, modification/deletion/rebinding detected."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _load():
    from obfuscator.hostguard import emit_hostguard_snippet
    ns = {}
    exec(compile(emit_hostguard_snippet(), "snippet", "exec"), ns)
    return ns


def test_additions_tolerated():
    ns = _load()
    host = {"a": 1}
    ns["bind_host"](host)
    host["payload_key"] = 42
    assert ns["check_host"](host) is True


def test_baseline_deletion_detected():
    ns = _load()
    host = {"a": 1}
    ns["bind_host"](host)
    del host["a"]
    try:
        ns["check_host"](host)
        raise AssertionError("baseline deletion undetected")
    except RuntimeError:
        pass


def test_rebind_refused():
    ns = _load()
    ns["bind_host"]({"a": 1})
    try:
        ns["bind_host"]({"b": 2})
        raise AssertionError("rebinding overwrote the baseline")
    except RuntimeError:
        pass


def test_exec_path_verifies():
    ns = _load()
    host = {}
    ns["_nx_hostguard_exec"](compile("x = 1", "<p>", "exec"), host)
    # a second exec into the same namespace must still pass (additions)
    ns["_nx_hostguard_exec"](compile("y = 2", "<p2>", "exec"), host)
    assert host["x"] == 1 and host["y"] == 2
